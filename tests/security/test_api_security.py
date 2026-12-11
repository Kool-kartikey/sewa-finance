"""Security, user isolation, CSV injection, outage fallback, and account deletion tests."""

from __future__ import annotations

import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(TESTS_DIR))

import unittest

from fixtures.scenarios import ist_dt

from sewa_finance.api import AuthError, SewaApiService


class _StubVerifier:
    def verify_token(self, token: str) -> str:
        mapping = {"tok-alice": "alice", "tok-bob": "bob"}
        if token not in mapping:
            raise AuthError("Invalid token")
        return mapping[token]


class TestApiSecurityAndIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.api = SewaApiService(_StubVerifier())
        self.h_alice = {"Authorization": "Bearer tok-alice"}
        self.h_bob = {"Authorization": "Bearer tok-bob"}

    def test_health_and_unauthenticated_rejected(self) -> None:
        h = self.api.handle("GET", "/v1/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.body, {"status": "ok", "version": "v1"})

        unauth = self.api.handle("GET", "/v1/budget/current")
        self.assertEqual(unauth.status_code, 401)

    def test_cross_user_isolation_and_idempotency(self) -> None:
        budget_payload = {
            "period_start": "2026-11-01",
            "period_end": "2026-11-30",
            "initial_declared_income_minor": 1500000,
            "future_variable_essentials_minor": 200000,
        }
        self.assertEqual(self.api.handle("PUT", "/v1/budget/current", self.h_alice, budget_payload).status_code, 200)
        self.assertEqual(self.api.handle("PUT", "/v1/budget/current", self.h_bob, budget_payload).status_code, 200)

        tx_payload = {
            "transaction_id": "tx_alice_1",
            "effective_at": ist_dt(2026, 11, 1, 10).isoformat(),
            "tx_type": "income",
            "amount_minor": 1500000,
            "idempotency_key": "idem-1",
            "description": "=CMD()",
        }
        r1 = self.api.handle("POST", "/v1/transactions", self.h_alice, tx_payload)
        self.assertEqual(r1.status_code, 201)
        r2 = self.api.handle("POST", "/v1/transactions", self.h_alice, tx_payload)
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.body["deduplicated"])

        # Bob cannot PATCH, DELETE, or overwrite Alice's transaction
        self.assertEqual(
            self.api.handle("PATCH", "/v1/transactions/tx_alice_1", self.h_bob, {"amount_minor": 1}).status_code,
            403,
        )
        self.assertEqual(
            self.api.handle("DELETE", "/v1/transactions/tx_alice_1", self.h_bob).status_code,
            403,
        )
        self.assertEqual(
            self.api.handle("POST", "/v1/transactions", self.h_bob, tx_payload).status_code,
            403,
        )

        # CSV export neutralizes formula injection
        exp = self.api.handle("GET", "/v1/export", self.h_alice, {"format": "csv"})
        self.assertEqual(exp.status_code, 200)
        self.assertIn("'=CMD()", exp.body)

        # Audit log contains no raw descriptions or balances
        for entry in self.api._audit_log:
            self.assertNotIn("=CMD()", str(entry))
            self.assertNotIn("1500000", str(entry))

    def test_model_outage_fallback_and_account_deletion(self) -> None:
        self.api.handle(
            "PUT",
            "/v1/budget/current",
            self.h_alice,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 1000000,
                "future_variable_essentials_minor": 0,
            },
        )
        self.api.handle("POST", "/v1/consent", self.h_alice, {"research_sharing_granted": True})
        rec = self.api.handle("GET", "/v1/recommendations/tomorrow", self.h_alice, as_of=ist_dt(2026, 11, 10))
        self.assertEqual(rec.status_code, 200)

        outage = self.api.handle(
            "GET", "/v1/forecasts", self.h_alice, as_of=ist_dt(2026, 11, 10), force_model_outage=True
        )
        self.assertEqual(outage.status_code, 200)
        self.assertEqual(outage.body["status"], "model_fallback")

        deleted = self.api.handle("DELETE", "/v1/account", self.h_alice)
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.api.handle("GET", "/v1/budget/current", self.h_alice).status_code, 404)


if __name__ == "__main__":
    unittest.main()
