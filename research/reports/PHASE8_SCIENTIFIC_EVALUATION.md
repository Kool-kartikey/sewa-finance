# S.E.W.A. Finance — Phase 8 Stage 8E: Scientific Evaluation Report

- **Date:** 2026-12-12 | **Seed:** `42` | **Python:** `3.14.3` | **CPU Cores:** `12`
- **Dependencies:** `numpy==2.3.5`, `scikit-learn==1.7.2`, `scipy==1.16.3`

---

## 1. MoneyData (`GB`/`GBP`, Single Individual, Untouched 15% Temporal Holdout)

| Model | N | MAE (pence) | MedianAE | RMSE | MASE | Bias | PB10 | PB50 | PB90 | Cov80 | Width80 | 95% MAE CI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `F0_naive` | 161 | 31249.8 | 15687.0 | 50205.4 | 1.355 | -28.9 | 9242.0 | 15624.9 | 10877.1 | 62.1% | 36065.7 | [25073.4, 37560.9] |
| `F0_seasonal_naive` | 161 | 23644.3 | 10900.0 | 39989.5 | 1.025 | -6867.8 | 4829.8 | 11826.6 | 9618.8 | 70.8% | 34332.0 | [18578.5, 29034.0] |
| `F1_ewma` | 161 | 25924.8 | 17662.0 | 37569.0 | 1.124 | +425.3 | 3425.0 | 12269.2 | 9851.1 | 67.7% | 40060.2 | [22037.9, 30298.4] |
| `F1_robust_median` | 161 | 19297.0 | 6490.0 | 36389.6 | 0.837 | -14181.1 | 2110.2 | 9628.4 | 9324.3 | 79.5% | 47088.2 | [14770.2, 24092.7] |
| `F2_hist_gbr` | 161 | 18672.4 | 3551.0 | 37152.0 | 0.810 | -16378.5 | 2097.6 | 9336.2 | 11581.7 | 73.3% | 28021.6 | [14112.9, 23755.3] |
| `F2_scale_ablation` | 161 | 18717.6 | 3774.0 | 37124.4 | 0.811 | -16585.3 | 2092.8 | 9358.8 | 11530.2 | 70.8% | 25777.3 | [14130.6, 23816.3] |
| `F6_CQR` | 161 | 18672.4 | 3551.0 | 37152.0 | 0.810 | -16378.5 | 2100.6 | 9336.2 | 10181.7 | 80.1% | 39440.3 | [14112.9, 23755.3] |
| `F7_two_part_hurdle` | 161 | 18795.0 | 3938.0 | 37329.4 | 0.815 | -16191.1 | 2138.9 | 9417.1 | 10644.3 | 73.9% | 35995.6 | [14149.8, 23970.6] |

### Multi-Horizon Recursive Uncertainty (`F6_CQR`, `delta=11374` pence)

| Horizon (days) | N | MAE (pence) | RMSE | Cov80 | Width80 |
|---:|---:|---:|---:|---:|---:|
| h=1 | 160 | 18757.7 | 37265.8 | 80.0% | 39417.5 |
| h=3 | 160 | 18711.4 | 37044.0 | 79.4% | 38982.4 |
| h=7 | 156 | 19231.6 | 37523.8 | 79.5% | 41674.4 |

### Category-Level & Missing-Observation Sensitivity (MoneyData Holdout)

| Category (`F1_ewma`) | N | MAE (pence) | MedianAE | Cov80 |
|---|---:|---:|---:|---:|
| `food_groceries` | 161 | 1721.1 | 791.0 | 44.1% |
| `shopping_leisure` | 161 | 2758.1 | 1652.0 | 86.3% |

| Dropped Observed Days | EWMA MAE | F6_CQR MAE | F6_CQR Cov80 |
|---:|---:|---:|---:|
| 0% | 25924.8 | 18672.4 | 80.1% |
| 20% | 26853.5 | 18680.1 | 79.5% |
| 40% | 25333.2 | 18705.1 | 80.1% |

---

## 2. Kenya Financial Diaries (`KE`/`KES`, Unseen-User Household Evaluation: 207 train / 45 val / 45 test)

| Model | N | MAE (KES cents) | MedianAE | RMSE | Bias | Cov80 | Width80 | 95% MAE CI |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `F0_naive` | 4180 | 58391.0 | 0.0 | 345439.9 | -954.0 | 79.8% | 88974.2 | [49391.7, 70626.3] |
| `F1_ewma` | 4180 | 55148.8 | 5937.5 | 328878.0 | -166.2 | 78.5% | 82205.6 | [46534.5, 67384.5] |
| `F1_robust_median` | 4180 | 36871.5 | 0.0 | 324896.5 | -28790.9 | 87.4% | 80722.6 | [28097.2, 49089.9] |
| `F3_regional_KE` | 4180 | 36874.5 | 7.0 | 324600.0 | -31713.1 | 91.6% | 1727194.0 | [28652.6, 48926.6] |
| `F5_personal` | 4180 | 37031.9 | 51.0 | 324439.5 | -29431.0 | 38.9% | 1818160.1 | [28712.5, 49205.2] |
| `F6_CQR_KE` | 4180 | 36874.5 | 7.0 | 324600.0 | -31713.1 | 91.6% | 1727194.0 | [28652.6, 48926.6] |

- **Per-User Median MAE:** `F1_ewma` = `21717.0` vs `F3_regional_KE` = `13010.1` KES cents.

### Cold-Start vs. Established Threshold Investigation (Provisional `10` / `60` Row Check)

| Observed History Days `k` | N | EWMA MAE | F6_CQR_KE MAE | F6_CQR_KE Cov80 |
|---:|---:|---:|---:|---:|
| 10 | 22 | 27384.5 | 26667.9 | 95.5% |
| 30 | 32 | 89147.7 | 66277.8 | 87.5% |
| 60 | 33 | 56615.3 | 45705.0 | 87.9% |
| 120 | 34 | 41204.4 | 20325.7 | 94.1% |

---

## 3. Production Lifecycle, Latency, Peak Memory & Concurrency

- **Cold Fit + Predict (`GET /v1/recommendations/tomorrow`):** `1090.06 ms`
- **Warm Cached Inference (`25` calls):** `p50 = 225.58 ms`, `p95 = 234.61 ms`
- **Concurrent Burst (`32` requests across `8` threads):** `11997.99 ms`, `all_200 = True`
- **Python Traced Peak Memory (`tracemalloc`):** `2.16 MiB`

---

## 4. Negative Findings, Unseen-Region Deferral & Dataset Limitations

1. **Unseen-Region Evaluation Deferred (Granularity & Source Confounding):** `moneydata_mendeley` (`individual`, `GB`) and `kenya_financial_diaries` (`household`, `KE`) cannot be pooled or leave-one-region-out evaluated without confounding household-vs-individual granularity and retail-bank-vs-interview methodology.
2. **Provisional `10`-Row / `60`-Row Thresholds Do Not Universally Generalize:** Thresholds observed on a single UK account must remain provisional; multi-user Kenyan household cold-start behavior confirms that cold-start uncertainty and sparse zero-inflated days require explicit CQR calibration and conservative deterministic fallback.
3. **No Indian Generalization Claimed:** Neither UK retail bank data nor Kenyan household diaries validate Indian `INR`/UPI spending.
