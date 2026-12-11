# S.E.W.A. Finance — State Checkpoint (2026-12-12)

- **Workspace & Git:** `c:\Users\atiwa\Downloads\SEWA FINANCE` (`master` -> `origin/main` at `0b8aecb` on `https://github.com/Kool-kartikey/sewa-finance`; **₹0** spend).
- **Phases 0–4 (Done):** Spec/decisions (`DEC-01`–`DEC-07`), exact minor-unit ledger/budget (`T-01`–`T-13`), MoneyData (`CC BY 4.0`) benchmark (`MAE 186.17 GBP`, `Cov80 80.12%`, `p95 9.481 ms`), `SLSQP` rolling optimizer (`P0`–`P3`), `/v1` `SewaApiService`.
- **Phase 5 & Container Prep (Done):** FastAPI adapter (`src/sewa_finance/api/fastapi_app.py`), `FirestoreSewaRepository`, `ensure_firebase_app()` (`FIREBASE_SERVICE_ACCOUNT_JSON` support), `Dockerfile` (`sewa-finance:hf-ready` built & live-tested on port `7860`), `firestore.rules`.
- **Phase 6 (Done):** Reproducible `RQ3`/`RQ4`/`RQ5` suite & report (`research/reports/PHASE6_DISSERTATION_REPORT.md`) — `0` policy violations, `73.72 GBP` mean pinball loss (`F2`), `1.59 MiB` peak fit RAM.
- **Firebase Project (`sewa-finance`, Spark ₹0):** Firestore (`asia-south1`), Auth (`Email/Password`), `firestore.rules` deployed, live smoke test passed & cleaned up.
- **Test Status:** `python -m unittest discover -s tests -v` -> **37/37 passing** (`0` skipped, `0` failures).
- **Open TODOs:** Frontend live at `https://sewa-finance.web.app`; backend live at `https://sewa-finance.onrender.com` (`/v1/health` `200 OK`); pushing CORS + `web/` to `origin/main`.
