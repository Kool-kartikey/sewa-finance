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


if __name__ == "__main__":
    unittest.main()
