# S.E.W.A. Finance — State Checkpoint (2026-12-11)

- **Workspace:** `c:\Users\atiwa\Downloads\SEWA FINANCE` (`.git` on `master` at `75ea3a3`; **₹0** spend).
- **Phases 0–4 (Done):** Spec/decisions (`DEC-01`–`DEC-07`), exact minor-unit ledger/budget (`T-01`–`T-13`), MoneyData (`CC BY 4.0`) benchmark (`MAE 186.17 GBP`, `Cov80 80.12%`, `p95 9.481 ms`), `SLSQP` rolling optimizer (`P0`–`P3`), `/v1` `SewaApiService`.
- **Phase 5 Path A + Persistence (Done):** FastAPI adapter (`src/sewa_finance/api/fastapi_app.py`), `SewaRepository` + `FirestoreSewaRepository` (`src/sewa_finance/api/repository.py`), `ensure_firebase_app()` (`FIREBASE_SERVICE_ACCOUNT_JSON` support), `Dockerfile` (`sewa-finance:hf-ready` built & live-tested on port `7860`), `firestore.rules`, local HTTP `p95 21.72 ms` (`/v1/recommendations/tomorrow`).
- **Phase 6 (Done):** Reproducible `RQ3`/`RQ4`/`RQ5` suite (`research/experiments/run_phase6_policy_and_rq_suite.py`) & report (`research/reports/PHASE6_DISSERTATION_REPORT.md`) — `0` policy violations, `73.72 GBP` mean pinball loss (`F2`), `1.59 MiB` peak fit RAM.
- **Firebase Project (Configured & Smoke-Tested):** `sewa-finance` (`SEWA Finance`, Spark ₹0 plan, `kartikeyatiwari03@gmail.com`) — Firestore (`asia-south1`, Production mode), Auth (`Email/Password`), `.firebaserc`/`firebase.json` added, `firestore.rules` deployed, live `FirestoreSewaRepository` + `FirebaseTokenVerifier` smoke test passed & cleaned up.
- **Test Status:** `python -m unittest discover -s tests -v` -> **37/37 passing** (`0` skipped, `0` failures).
- **Open TODOs:** Step 3 (GitHub remote push to `Kool-kartikey/sewa-finance`) and optional Render (`₹0`) Docker deploy.
