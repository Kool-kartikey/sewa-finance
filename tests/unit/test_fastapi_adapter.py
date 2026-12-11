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


if __name__ == "__main__":
    unittest.main()
