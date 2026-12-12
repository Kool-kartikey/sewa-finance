"""Predictive model lifecycle: versioned artifact caching and background training."""

from __future__ import annotations

import hashlib
import re
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from sewa_finance.forecast.boosting import SklearnQuantileBoostingForecaster
from sewa_finance.forecast.features import DailyObservation, rolling_origin_cutoffs
from sewa_finance.forecast.lagged_features import extract_features_for_next_day

MIN_NONZERO_DISCRETIONARY_DAYS = 3
MIN_HISTORY_DAYS_FOR_GBR = 7
MIN_CAUSAL_TRAIN_ROWS_FOR_GBR = 10


def compute_series_fingerprint(
    history: list[DailyObservation],
    target_field: str = "flexible_spend_minor",
) -> str:
    """Compute a deterministic SHA-256 digest of observed causal history."""
    h = hashlib.sha256()
    h.update(target_field.encode("utf-8"))
    for obs in history:
        val = getattr(obs, target_field)
        h.update(f"|{obs.day.isoformat()}:{int(obs.observed)}:{val}".encode("utf-8"))
    return h.hexdigest()


def build_causal_training_matrix(
    history: list[DailyObservation],
    target_field: str = "flexible_spend_minor",
    min_history_days: int = MIN_HISTORY_DAYS_FOR_GBR,
) -> tuple[np.ndarray, np.ndarray]:
    """Extract strictly causal (X, y) training rows from daily observations."""
    if len(history) <= min_history_days:
        return np.empty((0, 0), dtype=float), np.empty((0,), dtype=float)
    rows_x: list[list[float]] = []
    rows_y: list[float] = []
    for train_end_idx, target_idx in rolling_origin_cutoffs(len(history), min_train_days=min_history_days):
        target_obs = history[target_idx]
        target_val = getattr(target_obs, target_field)
        if not target_obs.observed or target_val is None:
            continue
        rows_x.append(extract_features_for_next_day(history[: train_end_idx + 1], target_field=target_field))
        rows_y.append(float(target_val))
    if not rows_x:
        return np.empty((0, 0), dtype=float), np.empty((0,), dtype=float)
    return np.asarray(rows_x, dtype=float), np.asarray(rows_y, dtype=float)


@dataclass(frozen=True)
class ModelArtifactMetadata:
    """Versioned metadata for a trained per-user forecasting artifact."""

    model_id: str
    model_version: str
    uid: str
    target_field: str
    model_name: str
    trained_at_utc: str
    n_train_rows: int
    n_observed_days: int
    n_nonzero_days: int
    data_fingerprint: str
    min_samples_leaf: int


@dataclass
class CachedForecastArtifact:
    """In-memory handle pairing metadata with a fitted HistGBR quantile forecaster."""

    metadata: ModelArtifactMetadata
    model: SklearnQuantileBoostingForecaster


def _safe_uid_slug(uid: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]", "_", uid)[:64] or "user"


class ForecastModelStore:
    """Thread-safe versioned artifact cache separating training from inference."""

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        max_users_in_memory: int = 256,
    ) -> None:
        self._cache_dir = Path(cache_dir) if cache_dir is not None else None
        if self._cache_dir is not None:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._max_users = max(1, max_users_in_memory)
        self._lock = threading.RLock()
        self._artifacts: dict[tuple[str, str], CachedForecastArtifact] = {}
        self._version_history: dict[tuple[str, str], list[ModelArtifactMetadata]] = {}
        self._inflight: dict[tuple[str, str, str], Future[Any]] = {}
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sewa-ml-train")

    def _disk_path(self, uid: str, target_field: str) -> Path | None:
        if self._cache_dir is None:
            return None
        return self._cache_dir / f"{_safe_uid_slug(uid)}__{target_field}.joblib"

    def _fit_artifact(
        self,
        uid: str,
        history: list[DailyObservation],
        target_field: str,
        fingerprint: str,
        X: np.ndarray,
        y: np.ndarray,
    ) -> CachedForecastArtifact:
        n_rows = len(X)
        leaf = max(2, min(20, n_rows // 4))
        model = SklearnQuantileBoostingForecaster(
            model_name="F2_hist_gbr_quantile",
            max_iter=60,
            max_depth=3,
            learning_rate=0.05,
            min_samples_leaf=leaf,
        )
        model.fit(X, y)
        observed_vals = [
            int(getattr(d, target_field))
            for d in history
            if d.observed and getattr(d, target_field) is not None
        ]
        meta = ModelArtifactMetadata(
            model_id=f"{_safe_uid_slug(uid)}:{target_field}",
            model_version=f"v{n_rows}-{fingerprint[:10]}",
            uid=uid,
            target_field=target_field,
            model_name=model.model_name,
            trained_at_utc=datetime.now(timezone.utc).isoformat(),
            n_train_rows=n_rows,
            n_observed_days=len(observed_vals),
            n_nonzero_days=sum(1 for v in observed_vals if v > 0),
            data_fingerprint=fingerprint,
            min_samples_leaf=leaf,
        )
        artifact = CachedForecastArtifact(metadata=meta, model=model)
        self._store_artifact(uid, target_field, artifact)
        return artifact

    def _store_artifact(self, uid: str, target_field: str, artifact: CachedForecastArtifact) -> None:
        key = (uid, target_field)
        with self._lock:
            if len(self._artifacts) >= self._max_users and key not in self._artifacts:
                oldest_key = next(iter(self._artifacts))
                self._artifacts.pop(oldest_key, None)
            self._artifacts[key] = artifact
            hist = self._version_history.setdefault(key, [])
            if not hist or hist[-1].model_version != artifact.metadata.model_version:
                hist.append(artifact.metadata)
            disk_path = self._disk_path(uid, target_field)
            if disk_path is not None:
                joblib.dump({"metadata": asdict(artifact.metadata), "model": artifact.model}, disk_path)

    def _load_from_disk(self, uid: str, target_field: str) -> CachedForecastArtifact | None:
        disk_path = self._disk_path(uid, target_field)
        if disk_path is None or not disk_path.exists():
            return None
        try:
            bundle = joblib.load(disk_path)
            meta = ModelArtifactMetadata(**bundle["metadata"])
            model = bundle["model"]
            artifact = CachedForecastArtifact(metadata=meta, model=model)
            with self._lock:
                self._artifacts[(uid, target_field)] = artifact
            return artifact
        except Exception:
            return None

    def get_or_train(
        self,
        uid: str,
        history: list[DailyObservation],
        target_field: str = "flexible_spend_minor",
        min_history_days: int = MIN_HISTORY_DAYS_FOR_GBR,
        min_train_rows: int = MIN_CAUSAL_TRAIN_ROWS_FOR_GBR,
        allow_background: bool = False,
    ) -> tuple[SklearnQuantileBoostingForecaster | None, ModelArtifactMetadata | None, bool]:
        """Return ``(model, metadata, cache_hit)`` without retraining unchanged histories."""
        fingerprint = compute_series_fingerprint(history, target_field=target_field)
        key = (uid, target_field)

        with self._lock:
            cached = self._artifacts.get(key)
        if cached is None:
            cached = self._load_from_disk(uid, target_field)

        if cached is not None and cached.metadata.data_fingerprint == fingerprint:
            return cached.model, cached.metadata, True

        X, y = build_causal_training_matrix(
            history,
            target_field=target_field,
            min_history_days=min_history_days,
        )
        if len(X) < min_train_rows:
            return None, None, False

        if cached is not None and allow_background:
            job_key = (uid, target_field, fingerprint)
            with self._lock:
                if job_key not in self._inflight:
                    hist_copy = list(history)
                    fut = self._executor.submit(
                        self._run_background_fit,
                        uid,
                        hist_copy,
                        target_field,
                        fingerprint,
                        X,
                        y,
                        job_key,
                    )
                    self._inflight[job_key] = fut
            return cached.model, cached.metadata, True

        artifact = self._fit_artifact(uid, history, target_field, fingerprint, X, y)
        return artifact.model, artifact.metadata, False

    def _run_background_fit(
        self,
        uid: str,
        history: list[DailyObservation],
        target_field: str,
        fingerprint: str,
        X: np.ndarray,
        y: np.ndarray,
        job_key: tuple[str, str, str],
    ) -> None:
        try:
            self._fit_artifact(uid, history, target_field, fingerprint, X, y)
        finally:
            with self._lock:
                self._inflight.pop(job_key, None)

    def wait_for_background_jobs(self, timeout: float = 10.0) -> None:
        """Wait for any pending background training jobs (useful in tests/shutdown)."""
        with self._lock:
            futures = list(self._inflight.values())
        for fut in futures:
            fut.result(timeout=timeout)

    def list_versions(self, uid: str, target_field: str = "flexible_spend_minor") -> list[ModelArtifactMetadata]:
        with self._lock:
            return list(self._version_history.get((uid, target_field), []))

    def invalidate(self, uid: str) -> None:
        """Purge all cached artifacts and version metadata for ``uid`` (e.g. account deletion)."""
        with self._lock:
            keys = [k for k in self._artifacts if k[0] == uid]
            for k in keys:
                self._artifacts.pop(k, None)
                self._version_history.pop(k, None)
                disk_path = self._disk_path(k[0], k[1])
                if disk_path is not None and disk_path.exists():
                    disk_path.unlink(missing_ok=True)
            for k in [k for k in self._version_history if k[0] == uid]:
                self._version_history.pop(k, None)
