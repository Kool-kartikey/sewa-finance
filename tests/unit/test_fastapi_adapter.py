"""Tests for FastAPI adapter auth helpers and production safety guards."""

from __future__ import annotations

import json
import os
import sys
import types
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))

import unittest

from sewa_finance.api.fastapi_app import DevTokenVerifier, build_default_verifier
from sewa_finance.api.firebase_init import ensure_firebase_app
from sewa_finance.api.service import AuthError


class TestFastApiAdapterAuth(unittest.TestCase):
    def test_dev_token_verifier_accepts_explicit_and_dev_prefix(self) -> None:
        v = DevTokenVerifier({"static-tok": "user-1"})
        self.assertEqual(v.verify_token("static-tok"), "user-1")
        self.assertEqual(v.verify_token("dev:alice"), "alice")
        with self.assertRaises(AuthError):
            v.verify_token("bad-token")
        with self.assertRaises(AuthError):
            v.verify_token("dev:")

    def test_production_blocks_dev_verifier(self) -> None:
        with mock.patch.dict(os.environ, {"SEWA_ENV": "production", "SEWA_AUTH_MODE": "dev"}):
            with self.assertRaises(RuntimeError):
                build_default_verifier()

    def test_production_requires_explicit_firebase_and_firestore(self) -> None:
        from sewa_finance.api.fastapi_app import build_default_rate_limiter, build_default_repository

        env_no_auth = {k: v for k, v in os.environ.items() if k not in {"SEWA_AUTH_MODE", "SEWA_STORAGE_MODE"}}
        env_no_auth["SEWA_ENV"] = "production"
        with mock.patch.dict(os.environ, env_no_auth, clear=True):
            with self.assertRaises(RuntimeError):
                build_default_verifier()
            with self.assertRaises(RuntimeError):
                build_default_repository()

        with mock.patch.dict(os.environ, {"SEWA_ENV": "production", "SEWA_STORAGE_MODE": "memory"}):
            with self.assertRaises(RuntimeError):
                build_default_repository()

        with mock.patch.dict(os.environ, {"SEWA_ENV": "invalid_env"}):
            with self.assertRaises(RuntimeError):
                build_default_verifier()

        with mock.patch.dict(os.environ, {"SEWA_RATE_LIMIT_PER_MIN": "0"}):
            with self.assertRaises(RuntimeError):
                build_default_rate_limiter()

    def test_firebase_token_verifier_checks_revoked_and_uid(self) -> None:
        from sewa_finance.api.fastapi_app import FirebaseTokenVerifier

        fb = types.ModuleType("firebase_admin")
        fb._apps = {"[DEFAULT]": object()}
        fb.get_app = mock.Mock(return_value=fb._apps["[DEFAULT]"])
        fb_auth = types.ModuleType("firebase_admin.auth")
        fb_auth.verify_id_token = mock.Mock(return_value={"uid": "user-123"})
        fb.auth = fb_auth

        with mock.patch.dict(sys.modules, {"firebase_admin": fb, "firebase_admin.auth": fb_auth}):
            verifier = FirebaseTokenVerifier()
            self.assertEqual(verifier.verify_token("good-tok"), "user-123")
            fb_auth.verify_id_token.assert_called_with("good-tok", check_revoked=True)

            fb_auth.verify_id_token.return_value = {"uid": " "}
            with self.assertRaises(AuthError):
                verifier.verify_token("missing-uid-tok")

            fb_auth.verify_id_token.side_effect = RuntimeError("RevokedIdTokenError")
            with self.assertRaises(AuthError):
                verifier.verify_token("revoked-tok")

    def test_unsupported_auth_mode_rejected(self) -> None:
        with mock.patch.dict(os.environ, {"SEWA_AUTH_MODE": "none"}):
            with self.assertRaises(RuntimeError):
                build_default_verifier()


class TestFirebaseInit(unittest.TestCase):
    def _fake_firebase_modules(self) -> tuple[types.ModuleType, types.ModuleType]:
        fb = types.ModuleType("firebase_admin")
        fb._apps = {}
        fb.get_app = mock.Mock(return_value="existing-app")
        fb.initialize_app = mock.Mock(return_value="new-app")
        creds = types.ModuleType("firebase_admin.credentials")
        creds.Certificate = mock.Mock(side_effect=lambda info: ("cert", info))
        fb.credentials = creds
        return fb, creds

    def test_uses_service_account_json_env(self) -> None:
        fb, creds = self._fake_firebase_modules()
        payload = {"type": "service_account", "project_id": "sewa-finance"}
        with mock.patch.dict(sys.modules, {"firebase_admin": fb, "firebase_admin.credentials": creds}):
            with mock.patch.dict(os.environ, {"FIREBASE_SERVICE_ACCOUNT_JSON": json.dumps(payload)}):
                app = ensure_firebase_app()
        self.assertEqual(app, "new-app")
        creds.Certificate.assert_called_once_with(payload)
        fb.initialize_app.assert_called_once_with(("cert", payload))

    def test_rejects_malformed_service_account_json(self) -> None:
        fb, creds = self._fake_firebase_modules()
        with mock.patch.dict(sys.modules, {"firebase_admin": fb, "firebase_admin.credentials": creds}):
            with mock.patch.dict(os.environ, {"FIREBASE_SERVICE_ACCOUNT_JSON": "{bad-json"}):
                with self.assertRaises(RuntimeError):
                    ensure_firebase_app()

    def test_falls_back_to_default_adc(self) -> None:
        fb, creds = self._fake_firebase_modules()
        env = {k: v for k, v in os.environ.items() if k != "FIREBASE_SERVICE_ACCOUNT_JSON"}
        with mock.patch.dict(sys.modules, {"firebase_admin": fb, "firebase_admin.credentials": creds}):
            with mock.patch.dict(os.environ, env, clear=True):
                app = ensure_firebase_app()
        self.assertEqual(app, "new-app")
        fb.initialize_app.assert_called_once_with()

    def test_fastapi_cors_headers_for_frontend(self) -> None:
        from fastapi.testclient import TestClient
        from sewa_finance.api.fastapi_app import create_app
        from sewa_finance.api.repository import InMemorySewaRepository
        from sewa_finance.api.service import SewaApiService
        from sewa_finance.api.fastapi_app import DevTokenVerifier

        svc = SewaApiService(DevTokenVerifier(), repository=InMemorySewaRepository())
        client = TestClient(create_app(service=svc))
        res = client.options(
            "/v1/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("access-control-allow-origin"), "http://localhost:5173")

    def test_budget_recommendation_and_historical_forecast_nonzero(self) -> None:
        from datetime import date, timedelta
        from fastapi.testclient import TestClient
        from sewa_finance.api.fastapi_app import DevTokenVerifier, create_app
        from sewa_finance.api.repository import InMemorySewaRepository
        from sewa_finance.api.service import SewaApiService

        svc = SewaApiService(DevTokenVerifier(), repository=InMemorySewaRepository())
        client = TestClient(create_app(service=svc))
        headers = {"Authorization": "Bearer dev:alice"}
        today = date.today()
        period_start = (today - timedelta(days=5)).isoformat()
        period_end = (today + timedelta(days=20)).isoformat()

        put_res = client.put(
            "/v1/budget/current",
            headers=headers,
            json={
                "period_start": period_start,
                "period_end": period_end,
                "initial_declared_income_minor": 5000000,
                "currency": "INR",
                "opening_allocated_minor": 5000000,
                "savings_rate": "0.20",
                "emergency_reserve_minor": 0,
                "future_variable_essentials_minor": 1500000,
                "state_version": 1,
            },
        )
        self.assertEqual(put_res.status_code, 200)

        # Log an expense 2 days ago (not today) to verify historical days are included in forecast.
        tx_day = (today - timedelta(days=2)).isoformat()
        tx_res = client.post(
            "/v1/transactions",
            headers=headers,
            json={
                "transaction_id": "tx-hist-1",
                "effective_at": f"{tx_day}T12:00:00+05:30",
                "tx_type": "expense",
                "status": "settled",
                "amount_minor": 45000,
                "currency": "INR",
                "category_id": "dining_cafe",
                "essential_flag": False,
                "description": "Lunch",
            },
        )
        self.assertEqual(tx_res.status_code, 201)

        rec = client.get("/v1/recommendations/tomorrow", headers=headers).json()
        self.assertEqual(rec["status"], "feasible")
        self.assertGreater(rec["cap_minor"], 0)

        fc = client.get("/v1/forecasts", headers=headers).json()
        self.assertGreater(fc["predicted_flexible_minor"], 0)
        self.assertIn("q10_minor", fc)
        self.assertIn("q90_minor", fc)

    def test_rate_limiter_and_malformed_json_rejected(self) -> None:
        from fastapi.testclient import TestClient
        from sewa_finance.api.fastapi_app import DevTokenVerifier, SlidingWindowRateLimiter, create_app
        from sewa_finance.api.repository import InMemorySewaRepository
        from sewa_finance.api.service import SewaApiService

        svc = SewaApiService(DevTokenVerifier(), repository=InMemorySewaRepository())
        limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60.0)
        client = TestClient(create_app(service=svc, rate_limiter=limiter))
        headers = {"Authorization": "Bearer dev:alice", "Content-Type": "application/json"}

        bad_json = client.post("/v1/transactions", headers=headers, content="{broken")
        self.assertEqual(bad_json.status_code, 400)
        self.assertEqual(bad_json.json()["error"], "invalid_json")

        non_obj = client.post("/v1/transactions", headers=headers, content="[1, 2]")
        self.assertEqual(non_obj.status_code, 400)
        self.assertEqual(non_obj.json()["error"], "invalid_json_object")

        # 3rd non-health request hits 429 rate limit
        blocked = client.get("/v1/budget/current", headers={"Authorization": "Bearer dev:alice"})
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("retry-after", blocked.headers)

        # /v1/health remains available for liveness probes
        self.assertEqual(client.get("/v1/health").status_code, 200)

    def test_ml_connected_recommendation_differentiates_histories_and_falls_back(self) -> None:
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo
        from sewa_finance.api.fastapi_app import DevTokenVerifier
        from sewa_finance.api.repository import InMemorySewaRepository
        from sewa_finance.api.service import SewaApiService

        svc = SewaApiService(DevTokenVerifier(), repository=InMemorySewaRepository())
        ist = ZoneInfo("Asia/Kolkata")
        # 2026-11-01 is Sunday; 2026-11-13 is Friday -> tomorrow (2026-11-14) is Saturday (weekend!)
        as_of = datetime(2026, 11, 13, 21, 0, tzinfo=ist)
        budget_payload = {
            "period_start": "2026-11-01",
            "period_end": "2026-11-30",
            "initial_declared_income_minor": 3000000,
            "currency": "INR",
            "opening_allocated_minor": 3000000,
            "savings_rate": "0.20",
            "emergency_reserve_minor": 0,
            "future_variable_essentials_minor": 400000,
            "state_version": 1,
        }

        def seed_user(uid: str, weekend_minor: int, weekday_minor: int) -> dict[str, str]:
            hdr = {"Authorization": f"Bearer dev:{uid}"}
            self.assertEqual(svc.handle("PUT", "/v1/budget/current", hdr, budget_payload).status_code, 200)
            # 13 days (Nov 1..Nov 13): 4 weekend days + 9 weekdays -> keep total spent identical!
            for d_off in range(13):
                day = datetime(2026, 11, 1, 12, 0, tzinfo=ist) + timedelta(days=d_off)
                amt = weekend_minor if day.weekday() >= 5 else weekday_minor
                self.assertEqual(
                    svc.handle(
                        "POST",
                        "/v1/transactions",
                        hdr,
                        {
                            "transaction_id": f"{uid}-tx-{d_off}",
                            "effective_at": day.isoformat(),
                            "tx_type": "expense",
                            "status": "settled",
                            "amount_minor": amt,
                            "currency": "INR",
                            "category_id": "dining_cafe",
                            "essential_flag": False,
                            "description": "Spend",
                        },
                    ).status_code,
                    201,
                )
            return hdr

        # 2026-11-01..2026-11-13 has 3 weekend days (Nov 1,7,8) and 10 weekdays:
        # Both users spend exactly 3*100000 + 10*15000 = 450,000 == 3*10000 + 10*42000 = 450,000!
        h_weekend = seed_user("weekend_user", weekend_minor=100000, weekday_minor=15000)
        h_weekday = seed_user("weekday_user", weekend_minor=10000, weekday_minor=42000)

        # Under P0_equal, both have identical remaining balance -> identical cap
        p0_we = svc.handle("GET", "/v1/recommendations/tomorrow", h_weekend, payload={"policy": "P0_equal"}, as_of=as_of).body
        p0_wd = svc.handle("GET", "/v1/recommendations/tomorrow", h_weekday, payload={"policy": "P0_equal"}, as_of=as_of).body
        self.assertEqual(p0_we["cap_minor"], p0_wd["cap_minor"])

        # Under P2_rolling_opt & P3_uncertainty_opt, tomorrow (Saturday) differs cleanly!
        for pol in ("P2_rolling_opt", "P3_uncertainty_opt"):
            rec_we = svc.handle("GET", "/v1/recommendations/tomorrow", h_weekend, payload={"policy": pol}, as_of=as_of).body
            rec_wd = svc.handle("GET", "/v1/recommendations/tomorrow", h_weekday, payload={"policy": pol}, as_of=as_of).body
            self.assertTrue(rec_we["forecast_used"])
            self.assertTrue(rec_wd["forecast_used"])
            self.assertEqual(rec_we["deterministic_cap_minor"], rec_wd["deterministic_cap_minor"])
            self.assertGreater(rec_we["cap_minor"], rec_wd["cap_minor"])
            self.assertGreaterEqual(rec_we["cap_minor"], 0)
            self.assertGreaterEqual(rec_wd["cap_minor"], 0)

        # Outage fallback preserves deterministic cap and marks forecast_used=False
        outage = svc.handle(
            "GET",
            "/v1/recommendations/tomorrow",
            h_weekend,
            as_of=as_of,
            force_model_outage=True,
        ).body
        self.assertFalse(outage["forecast_used"])
        self.assertEqual(outage["forecast_fallback_reason"], "FORECAST_OUTAGE_FALLBACK")
        self.assertEqual(outage["cap_minor"], outage["deterministic_cap_minor"])

    def test_cross_period_history_retained_and_zero_spend_confirmed(self) -> None:
        from datetime import date, datetime, timedelta
        from zoneinfo import ZoneInfo
        from sewa_finance.api.fastapi_app import DevTokenVerifier
        from sewa_finance.api.repository import InMemorySewaRepository
        from sewa_finance.api.service import SewaApiService

        svc = SewaApiService(DevTokenVerifier(), repository=InMemorySewaRepository())
        ist = ZoneInfo("Asia/Kolkata")
        hdr = {"Authorization": "Bearer dev:rollover_user"}

        # Initialize October period and log 22 days of transactions
        self.assertEqual(
            svc.handle(
                "PUT",
                "/v1/budget/current",
                hdr,
                {
                    "period_start": "2026-10-01",
                    "period_end": "2026-10-31",
                    "initial_declared_income_minor": 3000000,
                    "currency": "INR",
                    "opening_allocated_minor": 3000000,
                    "savings_rate": "0.20",
                    "future_variable_essentials_minor": 500000,
                    "state_version": 1,
                },
            ).status_code,
            200,
        )
        for d_off in range(22):
            day = datetime(2026, 10, 1, 12, 0, tzinfo=ist) + timedelta(days=d_off)
            self.assertEqual(
                svc.handle(
                    "POST",
                    "/v1/transactions",
                    hdr,
                    {
                        "transaction_id": f"oct-{d_off}",
                        "effective_at": day.isoformat(),
                        "tx_type": "expense",
                        "status": "settled",
                        "amount_minor": 25000 if day.weekday() >= 5 else 12000,
                        "currency": "INR",
                        "category_id": "dining_cafe",
                        "essential_flag": False,
                    },
                ).status_code,
                201,
            )

        # Roll over to November period (day 2 of November)
        self.assertEqual(
            svc.handle(
                "PUT",
                "/v1/budget/current",
                hdr,
                {
                    "period_start": "2026-11-01",
                    "period_end": "2026-11-30",
                    "initial_declared_income_minor": 3000000,
                    "currency": "INR",
                    "opening_allocated_minor": 3000000,
                    "savings_rate": "0.20",
                    "future_variable_essentials_minor": 500000,
                    "state_version": 2,
                },
            ).status_code,
            200,
        )
        # Confirm Nov 1 as explicit zero-spend day while Oct 25 remains missing (observed=False)
        self.assertEqual(
            svc.handle("POST", "/v1/days/confirm-zero", hdr, {"date": "2026-11-01"}).status_code,
            200,
        )

        as_of_nov2 = datetime(2026, 11, 2, 20, 0, tzinfo=ist)
        rec = svc.handle("GET", "/v1/recommendations/tomorrow", hdr, as_of=as_of_nov2).body
        # Retaining October history allows F2_hist_gbr_quantile on day 2 of November!
        self.assertTrue(rec["forecast_used"])
        self.assertEqual(rec["forecast_model"], "F2_hist_gbr_quantile")
        self.assertIsNotNone(rec["forecast_model_version"])
        self.assertFalse(rec["forecast_cache_hit"])

        # Second call hits cached artifact without retraining
        rec2 = svc.handle("GET", "/v1/recommendations/tomorrow", hdr, as_of=as_of_nov2).body
        self.assertTrue(rec2["forecast_cache_hit"])

        # Deterministic accounting remains strictly isolated to November (opening 30,000, no Oct expenses)
        self.assertEqual(rec["deterministic_cap_minor"], (3000000 - 600000 - 500000) // 28)

        # Verify confirmed zero-spend day (Nov 1) vs unlogged missing day (Oct 25)
        ledger = svc._load_ledger("rollover_user")
        assert ledger is not None
        user = svc._get_or_init_user("rollover_user")
        series = svc._build_ledger_series(ledger, user, as_of_nov2)
        by_day = {obs.day: obs for obs in series}
        self.assertTrue(by_day[date(2026, 11, 1)].observed)
        self.assertEqual(by_day[date(2026, 11, 1)].flexible_spend_minor, 0)
        self.assertFalse(by_day[date(2026, 10, 25)].observed)
        self.assertIsNone(by_day[date(2026, 10, 25)].flexible_spend_minor)

    def test_profile_regions_and_categorization_overrides_workflow(self) -> None:
        from sewa_finance.api.fastapi_app import DevTokenVerifier
        from sewa_finance.api.repository import InMemorySewaRepository
        from sewa_finance.api.service import SewaApiService

        svc = SewaApiService(DevTokenVerifier(), repository=InMemorySewaRepository())
        hdr = {"Authorization": "Bearer dev:region_cat_user"}

        # Configure unsupported region JP -> explicitly labeled unsupported_ml
        prof = svc.handle(
            "PUT",
            "/v1/profile",
            hdr,
            {"country": "JP", "currency": "JPY", "timezone": "Asia/Tokyo", "locale": "ja-JP"},
        )
        self.assertEqual(prof.status_code, 200)
        self.assertEqual(prof.body["region_support_status"], "unsupported_ml")
        self.assertFalse(prof.body["ml_validated"])

        svc.handle(
            "PUT",
            "/v1/budget/current",
            hdr,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 300000,
                "currency": "JPY",
                "opening_allocated_minor": 300000,
                "future_variable_essentials_minor": 50000,
            },
        )
        fc = svc.handle("GET", "/v1/forecasts", hdr).body
        self.assertEqual(fc["status"], "unsupported_ml")
        self.assertEqual(fc["region_code"], "JP")

        # Suggest Hindi/Hinglish category + auto-categorize transaction + abstain on unknown
        sug = svc.handle("POST", "/v1/categorize/suggest", hdr, {"description": "किराना sabzi"}).body
        self.assertEqual(sug["category_id"], "food_groceries")
        self.assertFalse(sug["abstained"])

        tx_auto = svc.handle(
            "POST",
            "/v1/transactions",
            hdr,
            {
                "transaction_id": "tx-auto-unk",
                "effective_at": "2026-11-05T12:00:00+09:00",
                "tx_type": "expense",
                "amount_minor": 1200,
                "currency": "JPY",
                "category_id": "auto",
                "description": "Vendor XYZ 9981",
            },
        ).body
        self.assertEqual(tx_auto["category_id"], "other_unknown")
        self.assertTrue(tx_auto["categorization_abstained"])

        # Correct category via PATCH -> persists override for future transactions
        patch = svc.handle(
            "PATCH",
            "/v1/transactions/tx-auto-unk",
            hdr,
            {"category_id": "shopping_leisure"},
        )
        self.assertEqual(patch.status_code, 200)

        sug_after = svc.handle("POST", "/v1/categorize/suggest", hdr, {"description": "Vendor XYZ 9981"}).body
        self.assertEqual(sug_after["category_id"], "shopping_leisure")
        self.assertFalse(sug_after["abstained"])
        self.assertEqual(sug_after["matched_rule"], "user_override")


if __name__ == "__main__":
    unittest.main()
