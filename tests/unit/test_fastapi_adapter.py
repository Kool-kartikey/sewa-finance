"""Tests for FastAPI adapter auth helpers and production safety guards."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))

import unittest

from sewa_finance.api.fastapi_app import DevTokenVerifier, build_default_verifier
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


if __name__ == "__main__":
    unittest.main()
