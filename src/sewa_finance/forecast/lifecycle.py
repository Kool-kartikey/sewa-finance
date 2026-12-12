"""Predictive model lifecycle: versioned artifact caching and background training."""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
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
    currency: str = "GLOBAL"
    trained_at_ns: int = 0


@dataclass
class CachedForecastArtifact:
    """In-memory handle pairing metadata with a fitted HistGBR quantile forecaster."""

    metadata: ModelArtifactMetadata
    model: SklearnQuantileBoostingForecaster


def _safe_uid_slug(uid: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]", "_", uid)[:64] or "user"


def _uid_hash(uid: str) -> str:
    return hashlib.sha256(uid.encode("utf-8")).hexdigest()[:24]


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
        self._artifacts: dict[tuple[str, str, str], CachedForecastArtifact] = {}
        self._version_history: dict[tuple[str, str, str], list[ModelArtifactMetadata]] = {}
        self._inflight: dict[tuple[str, str, str, str], Future[Any]] = {}
        self._inflight_cancels: dict[tuple[str, str, str, str], threading.Event] = {}
        self._deleted_epochs: dict[str, int] = {}
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sewa-ml-train")

    def _disk_path(self, uid: str, target_field: str, currency: str = "GLOBAL") -> Path | None:
        if self._cache_dir is None:
            return None
        curr_slug = re.sub(r"[^a-zA-Z0-9_-]", "_", currency.upper())[:12] or "GLOBAL"
        return self._cache_dir / f"{_uid_hash(uid)}__{curr_slug}__{target_field}.joblib"

    def _tombstone_path(self, uid: str) -> Path | None:
        if self._cache_dir is None:
            return None
        return self._cache_dir / ".tombstones" / f"{_uid_hash(uid)}.json"

    def _read_disk_tombstone_ns(self, uid: str) -> int:
        tpath = self._tombstone_path(uid)
        if tpath is None or not tpath.exists():
            return 0
        try:
            data = json.loads(tpath.read_text(encoding="utf-8"))
            return int(data.get("deleted_at_ns", 0))
        except Exception:
            return 0

    def _write_disk_tombstone(self, uid: str, deleted_at_ns: int) -> None:
        tpath = self._tombstone_path(uid)
        if tpath is None:
            return
        tpath.parent.mkdir(parents=True, exist_ok=True)
        tmp = tpath.with_suffix(".tmp")
        tmp.write_text(json.dumps({"deleted_at_ns": deleted_at_ns}), encoding="utf-8")
        os.replace(tmp, tpath)

    def _is_invalidated(self, uid: str, epoch: int, job_started_ns: int, cancel_event: threading.Event | None = None) -> bool:
        if cancel_event is not None and cancel_event.is_set():
            return True
        if self._deleted_epochs.get(uid, 0) != epoch:
            return True
        tomb_ns = self._read_disk_tombstone_ns(uid)
        if tomb_ns > 0 and job_started_ns <= tomb_ns:
            return True
        return False

    def _fit_artifact(
        self,
        uid: str,
        history: list[DailyObservation],
        target_field: str,
        fingerprint: str,
        X: np.ndarray,
        y: np.ndarray,
        currency: str = "GLOBAL",
        epoch: int | None = None,
        job_started_ns: int | None = None,
        cancel_event: threading.Event | None = None,
    ) -> CachedForecastArtifact | None:
        with self._lock:
            active_epoch = self._deleted_epochs.get(uid, 0) if epoch is None else epoch
            started_ns = time.time_ns() if job_started_ns is None else job_started_ns
            if self._is_invalidated(uid, active_epoch, started_ns, cancel_event):
                return None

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

        with self._lock:
            if self._is_invalidated(uid, active_epoch, started_ns, cancel_event):
                return None

        observed_vals = [
            int(getattr(d, target_field))
            for d in history
            if d.observed and getattr(d, target_field) is not None
        ]
        meta = ModelArtifactMetadata(
            model_id=f"{_uid_hash(uid)}:{currency}:{target_field}",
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
            currency=currency,
            trained_at_ns=started_ns,
        )
        artifact = CachedForecastArtifact(metadata=meta, model=model)
        stored = self._store_artifact(
            uid,
            target_field,
            artifact,
            currency=currency,
            epoch=active_epoch,
            job_started_ns=started_ns,
            cancel_event=cancel_event,
        )
        return artifact if stored else None

    def _store_artifact(
        self,
        uid: str,
        target_field: str,
        artifact: CachedForecastArtifact,
        currency: str = "GLOBAL",
        epoch: int | None = None,
        job_started_ns: int | None = None,
        cancel_event: threading.Event | None = None,
    ) -> bool:
        key = (uid, currency, target_field)
        with self._lock:
            check_epoch = self._deleted_epochs.get(uid, 0) if epoch is None else epoch
            check_ns = artifact.metadata.trained_at_ns if job_started_ns is None else job_started_ns
            if self._is_invalidated(uid, check_epoch, check_ns, cancel_event):
                return False
            if len(self._artifacts) >= self._max_users and key not in self._artifacts:
                oldest_key = next(iter(self._artifacts))
                self._artifacts.pop(oldest_key, None)
            self._artifacts[key] = artifact
            hist = self._version_history.setdefault(key, [])
            if not hist or hist[-1].model_version != artifact.metadata.model_version:
                hist.append(artifact.metadata)
            disk_path = self._disk_path(uid, target_field, currency=currency)
            if disk_path is not None:
                tmp_path = disk_path.with_suffix(".joblib.tmp")
                joblib.dump({"metadata": asdict(artifact.metadata), "model": artifact.model}, tmp_path)
                os.replace(tmp_path, disk_path)
            return True

    def _load_from_disk(
        self,
        uid: str,
        target_field: str,
        currency: str = "GLOBAL",
    ) -> CachedForecastArtifact | None:
        disk_path = self._disk_path(uid, target_field, currency=currency)
        if disk_path is None or not disk_path.exists():
            return None
        try:
            bundle = joblib.load(disk_path)
            meta = ModelArtifactMetadata(**bundle["metadata"])
            tomb_ns = self._read_disk_tombstone_ns(uid)
            if tomb_ns > 0 and meta.trained_at_ns <= tomb_ns:
                disk_path.unlink(missing_ok=True)
                return None
            model = bundle["model"]
            artifact = CachedForecastArtifact(metadata=meta, model=model)
            with self._lock:
                self._artifacts[(uid, currency, target_field)] = artifact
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
        currency: str = "GLOBAL",
    ) -> tuple[SklearnQuantileBoostingForecaster | None, ModelArtifactMetadata | None, bool]:
        """Return ``(model, metadata, cache_hit)`` without retraining unchanged histories."""
        fingerprint = compute_series_fingerprint(history, target_field=target_field)
        key = (uid, currency, target_field)

        with self._lock:
            cached = self._artifacts.get(key)
            if cached is not None:
                tomb_ns = self._read_disk_tombstone_ns(uid)
                if tomb_ns > 0 and cached.metadata.trained_at_ns <= tomb_ns:
                    self._artifacts.pop(key, None)
                    cached = None
        if cached is None:
            cached = self._load_from_disk(uid, target_field, currency=currency)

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
            job_key = (uid, currency, target_field, fingerprint)
            with self._lock:
                if job_key not in self._inflight:
                    hist_copy = list(history)
                    epoch = self._deleted_epochs.get(uid, 0)
                    started_ns = time.time_ns()
                    cancel_ev = threading.Event()
                    self._inflight_cancels[job_key] = cancel_ev
                    fut = self._executor.submit(
                        self._run_background_fit,
                        uid,
                        hist_copy,
                        target_field,
                        fingerprint,
                        X,
                        y,
                        job_key,
                        currency,
                        epoch,
                        started_ns,
                        cancel_ev,
                    )
                    self._inflight[job_key] = fut
            return cached.model, cached.metadata, True

        with self._lock:
            epoch = self._deleted_epochs.get(uid, 0)
            started_ns = time.time_ns()
        artifact = self._fit_artifact(
            uid,
            history,
            target_field,
            fingerprint,
            X,
            y,
            currency=currency,
            epoch=epoch,
            job_started_ns=started_ns,
        )
        if artifact is None:
            return None, None, False
        return artifact.model, artifact.metadata, False

    def _run_background_fit(
        self,
        uid: str,
        history: list[DailyObservation],
        target_field: str,
        fingerprint: str,
        X: np.ndarray,
        y: np.ndarray,
        job_key: tuple[str, str, str, str],
        currency: str,
        epoch: int,
        job_started_ns: int,
        cancel_event: threading.Event,
    ) -> None:
        try:
            self._fit_artifact(
                uid,
                history,
                target_field,
                fingerprint,
                X,
                y,
                currency=currency,
                epoch=epoch,
                job_started_ns=job_started_ns,
                cancel_event=cancel_event,
            )
        finally:
            with self._lock:
                self._inflight.pop(job_key, None)
                self._inflight_cancels.pop(job_key, None)

    def wait_for_background_jobs(self, timeout: float = 10.0) -> None:
        """Wait for any pending background training jobs (useful in tests/shutdown)."""
        with self._lock:
            futures = list(self._inflight.values())
        for fut in futures:
            if fut.cancelled():
                continue
            try:
                fut.result(timeout=timeout)
            except Exception:
                pass

    def list_versions(
        self,
        uid: str,
        target_field: str = "flexible_spend_minor",
        currency: str = "GLOBAL",
    ) -> list[ModelArtifactMetadata]:
        with self._lock:
            return list(self._version_history.get((uid, currency, target_field), []))

    def invalidate(self, uid: str) -> None:
        """Purge all cached artifacts, cancel pending training, and tombstone ``uid``."""
        with self._lock:
            self._deleted_epochs[uid] = self._deleted_epochs.get(uid, 0) + 1
            self._write_disk_tombstone(uid, time.time_ns())

            for jk, ev in list(self._inflight_cancels.items()):
                if jk[0] == uid:
                    ev.set()
            for jk, fut in list(self._inflight.items()):
                if jk[0] == uid:
                    fut.cancel()
                    if fut.cancelled():
                        self._inflight.pop(jk, None)
                        self._inflight_cancels.pop(jk, None)

            for k in [k for k in self._artifacts if k[0] == uid]:
                self._artifacts.pop(k, None)
            for k in [k for k in self._version_history if k[0] == uid]:
                self._version_history.pop(k, None)

            if self._cache_dir is not None and self._cache_dir.exists():
                uid_prefix = f"{_uid_hash(uid)}__"
                legacy_prefix = f"{_safe_uid_slug(uid)}__"
                for p in list(self._cache_dir.iterdir()):
                    if p.is_file() and (p.name.startswith(uid_prefix) or p.name.startswith(legacy_prefix)):
                        p.unlink(missing_ok=True)
