"""Global-Regional-Personal (F3-F5), Conformal CQR (F6), and Two-Part Hurdle (F7) models."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from typing import Literal, Sequence

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier

from sewa_finance.domain.exceptions import ValidationError
from sewa_finance.forecast.baselines import (
    EwmaBaselineForecaster,
    ForecastPoint,
    _repair_quantiles,
)
from sewa_finance.forecast.boosting import SklearnQuantileBoostingForecaster
from sewa_finance.forecast.features import DailyObservation, rolling_origin_cutoffs
from sewa_finance.forecast.lagged_features import (
    DEFAULT_KNOWN_REGIONS,
    encode_region_onehot,
    extract_scale_independent_features,
)
from sewa_finance.forecast.personal import PersonalResidualCalibrator


def validate_granularity_homogeneity(
    granularities: Sequence[Literal["individual", "household"]],
    allow_mixed_justification: str | None = None,
) -> None:
    """Reject combining household-level and individual-level targets without justification."""
    distinct = set(granularities)
    if len(distinct) > 1 and not (allow_mixed_justification and allow_mixed_justification.strip()):
        raise ValidationError(
            "Cannot combine 'individual' and 'household' targets in one training pool "
            "without an explicit methodological justification."
        )


@dataclass(frozen=True)
class RegionSufficiencyDecision:
    """Explicit gate determining whether a region has enough data for an F3 regional model."""

    region_code: str
    sufficient_for_f3: bool
    n_entities: int
    n_train_rows: int
    status_label: str
    reason: str


def check_region_data_sufficiency(
    region_code: str,
    n_entities: int,
    n_train_rows: int,
    min_entities: int = 5,
    min_train_rows: int = 100,
) -> RegionSufficiencyDecision:
    """Defer regional model training if multi-user regional evidence is insufficient."""
    if n_entities < min_entities or n_train_rows < min_train_rows:
        return RegionSufficiencyDecision(
            region_code=region_code,
            sufficient_for_f3=False,
            n_entities=n_entities,
            n_train_rows=n_train_rows,
            status_label="deferred_to_deterministic_or_personal_baseline",
            reason=(
                f"Region {region_code} has {n_entities} entities and {n_train_rows} rows "
                f"(requires >= {min_entities} entities and >= {min_train_rows} rows)."
            ),
        )
    return RegionSufficiencyDecision(
        region_code=region_code,
        sufficient_for_f3=True,
        n_entities=n_entities,
        n_train_rows=n_train_rows,
        status_label="f3_regional_eligible",
        reason="Sufficient multi-user regional history.",
    )


class ConformalQuantileCalibrator:
    """F6: Split-conformal CQR uncertainty calibration for [q10, q90] intervals."""

    def __init__(self, alpha: float = 0.20) -> None:
        if not (0.0 < alpha < 1.0):
            raise ValueError("alpha must be in (0, 1).")
        self.alpha = alpha
        self.delta_minor: int = 0
        self._fitted = False

    def fit(self, y_true_minor: Sequence[int], preds: Sequence[ForecastPoint]) -> ConformalQuantileCalibrator:
        if len(y_true_minor) != len(preds) or not preds:
            self.delta_minor = 0
            self._fitted = False
            return self
        scores = sorted(
            max(p.q10_minor - y, y - p.q90_minor)
            for y, p in zip(y_true_minor, preds)
        )
        n = len(scores)
        q_level = min(1.0, math.ceil((n + 1) * (1.0 - self.alpha)) / n)
        idx = min(n - 1, max(0, int(math.ceil(q_level * n)) - 1))
        self.delta_minor = int(scores[idx])
        self._fitted = True
        return self

    def calibrate(self, pred: ForecastPoint) -> ForecastPoint:
        if not self._fitted:
            return pred
        q10_adj = max(0, pred.q10_minor - self.delta_minor)
        q90_adj = max(q10_adj, pred.q90_minor + self.delta_minor)
        p, q10, q50, q90 = _repair_quantiles(pred.point_minor, q10_adj, pred.q50_minor, q90_adj)
        return ForecastPoint(p, q10, q50, q90, f"{pred.model_name}+CQR")


class TwoPartHurdleForecaster:
    """F7: Two-part hurdle model separating P(spend > 0 | X) and E[spend | spend > 0, X]."""

    model_name = "F7_two_part_hurdle"

    def __init__(
        self,
        max_iter: int = 60,
        max_depth: int = 3,
        learning_rate: float = 0.05,
        min_samples_leaf: int = 10,
        random_state: int = 42,
    ) -> None:
        self._clf = HistGradientBoostingClassifier(
            max_iter=max_iter,
            max_depth=max_depth,
            learning_rate=learning_rate,
            min_samples_leaf=min_samples_leaf,
            random_state=random_state,
            early_stopping=False,
        )
        self._amount_model = SklearnQuantileBoostingForecaster(
            model_name=self.model_name,
            max_iter=max_iter,
            max_depth=max_depth,
            learning_rate=learning_rate,
            min_samples_leaf=max(2, min_samples_leaf),
            random_state=random_state,
        )
        self._base_prob: float = 0.0
        self._clf_fitted: bool = False
        self._pos_mean: float = 0.0
        self._amount_fitted: bool = False

    def fit(self, X: np.ndarray, y: np.ndarray) -> TwoPartHurdleForecaster:
        if len(X) < 10:
            raise ValueError("Need at least 10 rows to fit F7_two_part_hurdle.")
        y_pos_mask = y > 0
        y_bin = y_pos_mask.astype(int)
        self._base_prob = float(np.mean(y_bin))

        if 0 < int(np.sum(y_bin)) < len(y_bin):
            self._clf.fit(X, y_bin)
            self._clf_fitted = True
        else:
            self._clf_fitted = False

        X_pos = X[y_pos_mask]
        y_pos = y[y_pos_mask]
        self._pos_mean = float(np.mean(y_pos)) if len(y_pos) > 0 else 0.0
        if len(X_pos) >= 10:
            self._amount_model.fit(X_pos, y_pos)
            self._amount_fitted = True
        else:
            self._amount_fitted = False
        return self

    def predict_occurrence_prob(self, feat_row: list[float]) -> float:
        if not self._clf_fitted:
            return self._base_prob
        probs = self._clf.predict_proba(np.asarray([feat_row], dtype=float))[0]
        return float(probs[1])

    def predict_from_features(self, feat_row: list[float], scale_multiplier: float = 1.0) -> ForecastPoint:
        p_occ = self.predict_occurrence_prob(feat_row)
        if self._amount_fitted:
            cond = self._amount_model.predict_from_features(feat_row, scale_multiplier=scale_multiplier)
            cond_point = cond.point_minor
            cond_q10 = cond.q10_minor
            cond_q50 = cond.q50_minor
            cond_q90 = cond.q90_minor
        else:
            cond_point = int(round(self._pos_mean * scale_multiplier))
            cond_q10 = int(round(0.5 * cond_point))
            cond_q50 = cond_point
            cond_q90 = int(round(1.5 * cond_point))

        # Expected unconditional spend = P(Y > 0 | X) * E[Y | Y > 0, X]
        point = int(round(p_occ * cond_point))
        # Zero-inflated quantile thresholds: P(Y == 0) = 1 - p_occ
        p_zero = 1.0 - p_occ
        q10 = 0 if p_zero >= 0.10 else cond_q10
        q50 = 0 if p_zero >= 0.50 else cond_q50
        q90 = 0 if p_zero >= 0.90 else cond_q90
        p, q10, q50, q90 = _repair_quantiles(point, q10, q50, q90)
        return ForecastPoint(p, q10, q50, q90, self.model_name)


@dataclass(frozen=True)
class EntitySeriesInput:
    """Single entity's causal history with explicit granularity and region metadata."""

    entity_id: str
    region_code: str
    entity_granularity: Literal["individual", "household"]
    series: list[DailyObservation]
    declared_income_minor: int | None = None
    daily_budget_cap_minor: int | None = None


def build_scaled_entity_rows(
    entity: EntitySeriesInput,
    target_field: str = "flexible_spend_minor",
    min_history_days: int = 14,
    include_region_onehot: bool = False,
    known_regions: tuple[str, ...] = DEFAULT_KNOWN_REGIONS,
) -> tuple[list[list[float]], list[float], list[float]]:
    """Build causal scale-normalized (X, y_norm, scales) rows for one entity."""
    if len(entity.series) <= min_history_days:
        return [], [], []
    rows_x: list[list[float]] = []
    rows_y: list[float] = []
    scales: list[float] = []

    for train_end_idx, target_idx in rolling_origin_cutoffs(len(entity.series), min_train_days=min_history_days):
        target_obs = entity.series[target_idx]
        target_val = getattr(target_obs, target_field)
        if not target_obs.observed or target_val is None:
            continue
        hist_slice = entity.series[: train_end_idx + 1]
        obs_vals = [
            float(getattr(d, target_field))
            for d in hist_slice
            if d.observed and getattr(d, target_field) is not None
        ]
        scale = statistics.median(obs_vals[-28:]) if obs_vals else 1.0
        if scale <= 0.0:
            scale = statistics.fmean(obs_vals[-28:]) if obs_vals else 1.0
        if scale <= 0.0:
            scale = 1.0

        feats = extract_scale_independent_features(
            hist_slice,
            target_field=target_field,
            declared_income_minor=entity.declared_income_minor,
            daily_budget_cap_minor=entity.daily_budget_cap_minor,
        )
        if include_region_onehot:
            feats.extend(encode_region_onehot(entity.region_code, known_regions=known_regions))
        rows_x.append(feats)
        rows_y.append(float(target_val) / scale)
        scales.append(scale)
    return rows_x, rows_y, scales


class GrpForecastSuite:
    """Manages F3 (regional), F4 (global + one-hot region), and F5 (personalization) safely."""

    def __init__(
        self,
        known_regions: tuple[str, ...] = DEFAULT_KNOWN_REGIONS,
        min_entities_per_region: int = 5,
        min_rows_per_region: int = 100,
    ) -> None:
        self.known_regions = known_regions
        self.min_entities_per_region = min_entities_per_region
        self.min_rows_per_region = min_rows_per_region
        self.regional_decisions: dict[str, RegionSufficiencyDecision] = {}
        self.regional_models: dict[str, SklearnQuantileBoostingForecaster] = {}
        self.global_model: SklearnQuantileBoostingForecaster | None = None
        self.personal_calibrator = PersonalResidualCalibrator()

    def fit(
        self,
        entities: Sequence[EntitySeriesInput],
        target_field: str = "flexible_spend_minor",
        min_history_days: int = 14,
        allow_mixed_granularity_justification: str | None = None,
    ) -> GrpForecastSuite:
        validate_granularity_homogeneity(
            [e.entity_granularity for e in entities],
            allow_mixed_justification=allow_mixed_granularity_justification,
        )

        by_region: dict[str, list[EntitySeriesInput]] = {}
        for ent in entities:
            by_region.setdefault(ent.region_code.strip().upper(), []).append(ent)

        global_x: list[list[float]] = []
        global_y: list[float] = []

        for reg, reg_entities in by_region.items():
            reg_x: list[list[float]] = []
            reg_y: list[float] = []
            for ent in reg_entities:
                ex, ey, _ = build_scaled_entity_rows(
                    ent,
                    target_field=target_field,
                    min_history_days=min_history_days,
                    include_region_onehot=False,
                    known_regions=self.known_regions,
                )
                reg_x.extend(ex)
                reg_y.extend(ey)

                gx, gy, _ = build_scaled_entity_rows(
                    ent,
                    target_field=target_field,
                    min_history_days=min_history_days,
                    include_region_onehot=True,
                    known_regions=self.known_regions,
                )
                global_x.extend(gx)
                global_y.extend(gy)

            dec = check_region_data_sufficiency(
                reg,
                n_entities=len(reg_entities),
                n_train_rows=len(reg_x),
                min_entities=self.min_entities_per_region,
                min_train_rows=self.min_rows_per_region,
            )
            self.regional_decisions[reg] = dec
            if dec.sufficient_for_f3:
                m_reg = SklearnQuantileBoostingForecaster(
                    model_name=f"F3_regional_{reg}",
                    max_iter=60,
                    max_depth=3,
                    learning_rate=0.05,
                    min_samples_leaf=max(5, min(20, len(reg_x) // 10)),
                )
                m_reg.fit(np.asarray(reg_x, dtype=float), np.asarray(reg_y, dtype=float))
                self.regional_models[reg] = m_reg

        if len(global_x) >= 20:
            self.global_model = SklearnQuantileBoostingForecaster(
                model_name="F4_global_region_onehot",
                max_iter=80,
                max_depth=4,
                learning_rate=0.05,
                min_samples_leaf=max(5, min(25, len(global_x) // 15)),
            )
            self.global_model.fit(np.asarray(global_x, dtype=float), np.asarray(global_y, dtype=float))
        return self

    def predict_next_f3(self, entity: EntitySeriesInput, target_field: str = "flexible_spend_minor") -> ForecastPoint:
        reg = entity.region_code.strip().upper()
        model = self.regional_models.get(reg)
        if model is None:
            fb = EwmaBaselineForecaster().predict_next(entity.series, target_field=target_field)
            return ForecastPoint(fb.point_minor, fb.q10_minor, fb.q50_minor, fb.q90_minor, f"{fb.model_name}_region_deferred")
        scale = self._entity_scale(entity.series, target_field)
        feats = extract_scale_independent_features(
            entity.series,
            target_field=target_field,
            declared_income_minor=entity.declared_income_minor,
            daily_budget_cap_minor=entity.daily_budget_cap_minor,
        )
        return model.predict_from_features(feats, scale_multiplier=scale)

    def predict_next_f4(self, entity: EntitySeriesInput, target_field: str = "flexible_spend_minor") -> ForecastPoint:
        if self.global_model is None:
            return EwmaBaselineForecaster().predict_next(entity.series, target_field=target_field)
        scale = self._entity_scale(entity.series, target_field)
        feats = extract_scale_independent_features(
            entity.series,
            target_field=target_field,
            declared_income_minor=entity.declared_income_minor,
            daily_budget_cap_minor=entity.daily_budget_cap_minor,
        )
        feats.extend(encode_region_onehot(entity.region_code, known_regions=self.known_regions))
        return self.global_model.predict_from_features(feats, scale_multiplier=scale)

    def predict_next_f5(
        self,
        entity: EntitySeriesInput,
        recent_residuals_minor: list[int],
        target_field: str = "flexible_spend_minor",
    ) -> ForecastPoint:
        base = self.predict_next_f4(entity, target_field=target_field)
        return self.personal_calibrator.calibrate(base, recent_residuals_minor)

    @staticmethod
    def _entity_scale(series: list[DailyObservation], target_field: str) -> float:
        obs_vals = [
            float(getattr(d, target_field))
            for d in series
            if d.observed and getattr(d, target_field) is not None
        ]
        scale = statistics.median(obs_vals[-28:]) if obs_vals else 1.0
        if scale <= 0.0:
            scale = statistics.fmean(obs_vals[-28:]) if obs_vals else 1.0
        return scale if scale > 0.0 else 1.0
