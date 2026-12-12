"""Stage 8A verification: CSV integrity, currency migration, deletion races, and async isolation."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(TESTS_DIR))

from sewa_finance.api.fastapi_app import (
    DevTokenVerifier,
    MAX_REQUEST_BODY_BYTES,
    SlidingWindowRateLimiter,
    create_app,
)
from sewa_finance.api.repository import InMemorySewaRepository
from sewa_finance.api.service import AuthError, SewaApiService, TokenClaims
from sewa_finance.categorize.csv_import import parse_and_preview_csv, redact_csv_description
from sewa_finance.domain.money import Money, minor_unit_decimals, minor_unit_factor
from sewa_finance.forecast.features import DailyObservation
from sewa_finance.forecast.lifecycle import ForecastModelStore


class _ClaimsStubVerifier:
    """Stub token verifier supporting issued_at claims and revocation tracking."""

    def __init__(self) -> None:
        self.revoked_uids: list[str] = []
        self._tokens: dict[str, TokenClaims] = {}

    def register(self, token: str, uid: str, issued_at: int) -> None:
        self._tokens[token] = TokenClaims(uid=uid, issued_at=issued_at)

    def verify_token_claims(self, token: str) -> TokenClaims:
        if token not in self._tokens:
            raise AuthError("Invalid token")
        return self._tokens[token]

    def verify_token(self, token: str) -> str:
        return self.verify_token_claims(token).uid

    def revoke_user(self, uid: str) -> None:
        self.revoked_uids.append(uid)


class TestStage8aCsvIntegrity(unittest.TestCase):
    def test_csv_distinguishes_types_and_never_assumes_unknown_credit_is_income(self) -> None:
        csv_text = "\n".join(
            [
                "Date,Description,Debit,Credit",
                "01/11/2026,Monthly Salary Payroll,,50000.00",
                "02/11/2026,NEFT CR ACME 9981209876,,4500.00",
                "03/11/2026,Refund Amazon Order,,599.00",
                "04/11/2026,Self Transfer Own Account,,10000.00",
                "05/11/2026,PPF Savings Transfer,2000.00,",
                "06/11/2026,Loan Disbursal NBFC,,25000.00",
                '07/11/2026,"Filter Coffee\nKoramangala",150.00,',
                '07/11/2026,"Filter Coffee\nKoramangala",150.00,',
            ]
        )
        prev = parse_and_preview_csv(csv_text, target_currency="INR", date_format="DMY")
        self.assertEqual(prev.rejected_rows, ())

        ready_by_desc = [(r.description, r.proposed_type, r.amount_minor) for r in prev.ready_rows]
        self.assertIn(("Monthly Salary Payroll", "income", 5000000), ready_by_desc)
        self.assertIn(("Self Transfer Own Account", "transfer", 1000000), ready_by_desc)
        self.assertIn(("PPF Savings Transfer", "savings_transfer", 200000), ready_by_desc)

        # Both identical same-day coffees must be preserved with distinct IDs
        coffees = [r for r in prev.ready_rows if "Filter Coffee" in r.description]
        self.assertEqual(len(coffees), 2)
        self.assertNotEqual(coffees[0].transaction_id, coffees[1].transaction_id)
        self.assertNotEqual(coffees[0].idempotency_key, coffees[1].idempotency_key)

        # Generic credit, refund, and loan disbursal MUST require confirmation (never silent income)
        unres = {r.description: r for r in prev.unresolved_rows}
        self.assertEqual(unres["NEFT CR ACME [ref]"].proposed_type, "unknown")
        self.assertTrue(unres["NEFT CR ACME [ref]"].requires_confirmation)
        self.assertEqual(unres["Refund Amazon Order"].proposed_type, "refund")
        self.assertEqual(unres["Loan Disbursal NBFC"].proposed_type, "debt_proceed")

    def test_signed_amounts_regional_dates_currency_and_invalid_rows_rejected(self) -> None:
        # US MDY format, signed amounts, USD target currency
        csv_us = "\n".join(
            [
                "Date,Description,Amount,Currency",
                "05/11/2026,Trader Joes Groceries,-45.25,USD",
                "05/12/2026,Mystery Deposit,+300.00,USD",
                "05/13/2026,Foreign Charge,-100.00,INR",
                "02/30/2026,Invalid Leap Date,-10.00,USD",
                "05/14/2026,Bad Precision,-10.123,USD",
            ]
        )
        prev = parse_and_preview_csv(csv_us, target_currency="USD", timezone_name="America/New_York", date_format="MDY")
        self.assertEqual(len(prev.ready_rows), 1)
        self.assertEqual(prev.ready_rows[0].iso_date, "2026-05-11")
        self.assertEqual(prev.ready_rows[0].amount_minor, 4525)
        self.assertEqual(len(prev.unresolved_rows), 1)
        self.assertEqual(prev.unresolved_rows[0].proposed_type, "unknown")

        reasons = [r.reason_code for r in prev.rejected_rows]
        self.assertIn("CURRENCY_MISMATCH", reasons)
        self.assertIn("INVALID_DATE", reasons)
        self.assertIn("INVALID_MINOR_PRECISION", reasons)

    def test_overlapping_and_reordered_statements_deduplicate_without_dropping_same_day_twins(self) -> None:
        svc = SewaApiService(DevTokenVerifier(), repository=InMemorySewaRepository())
        hdr = {"Authorization": "Bearer dev:csv_user"}
        svc.handle(
            "PUT",
            "/v1/budget/current",
            hdr,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 5000000,
                "future_variable_essentials_minor": 1000000,
            },
        )
        stmt_a = "\n".join(
            [
                "Date,Description,Debit,Credit",
                "2026-11-01,Metro Card,50.00,",
                "2026-11-02,Chai Tapri,20.00,",
                "2026-11-02,Chai Tapri,20.00,",
            ]
        )
        # Statement B is reversed order and overlaps Nov 2 while adding Nov 3
        stmt_b = "\n".join(
            [
                "Date,Description,Debit,Credit",
                "2026-11-03,Kirana Milk,65.00,",
                "2026-11-02,Chai Tapri,20.00,",
                "2026-11-02,Chai Tapri,20.00,",
            ]
        )

        p1 = svc.handle("POST", "/v1/transactions/import/preview", hdr, {"csv_text": stmt_a}).body
        c1 = svc.handle(
            "POST",
            "/v1/transactions/import/commit",
            hdr,
            {
                "rows": [
                    {**r, "tx_type": r["proposed_type"]}
                    for r in p1["ready_rows"]
                ]
            },
        )
        self.assertEqual(c1.status_code, 200)
        self.assertEqual(c1.body["created"], 3)

        p2 = svc.handle("POST", "/v1/transactions/import/preview", hdr, {"csv_text": stmt_b}).body
        c2 = svc.handle(
            "POST",
            "/v1/transactions/import/commit",
            hdr,
            {
                "rows": [
                    {**r, "tx_type": r["proposed_type"]}
                    for r in p2["ready_rows"]
                ]
            },
        )
        self.assertEqual(c2.status_code, 200)
        self.assertEqual(c2.body["created"], 1)
        self.assertEqual(c2.body["deduplicated"], 2)

        txs = svc.handle("GET", "/v1/transactions", hdr).body["transactions"]
        self.assertEqual(len(txs), 4)

    def test_commit_rejects_unresolved_unknown_credit_and_redaction_strips_identifiers(self) -> None:
        red = redact_csv_description("=CMD() UPI to alice@okaxis 9876543210 PAN ABCDE1234F")
        self.assertNotIn("alice@okaxis", red)
        self.assertNotIn("9876543210", red)
        self.assertNotIn("ABCDE1234F", red)
        self.assertFalse(red.startswith("="))

        svc = SewaApiService(DevTokenVerifier(), repository=InMemorySewaRepository())
        hdr = {"Authorization": "Bearer dev:csv_unk"}
        svc.handle(
            "PUT",
            "/v1/budget/current",
            hdr,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 1000000,
                "future_variable_essentials_minor": 100000,
            },
        )
        prev = svc.handle(
            "POST",
            "/v1/transactions/import/preview",
            hdr,
            {"csv_text": "Date,Description,Debit,Credit\n2026-11-05,Deposit XYZ,,5000.00\n"},
        ).body
        self.assertEqual(prev["unresolved_count"], 1)
        bad_commit = svc.handle(
            "POST",
            "/v1/transactions/import/commit",
            hdr,
            {"rows": [{**prev["unresolved_rows"][0], "tx_type": "unknown"}]},
        )
        self.assertEqual(bad_commit.status_code, 400)


class TestStage8aCurrencyMigrationAndTimezones(unittest.TestCase):
    def test_unsafe_currency_change_blocked_and_explicit_migration_preserves_history(self) -> None:
        svc = SewaApiService(DevTokenVerifier(), repository=InMemorySewaRepository())
        hdr = {"Authorization": "Bearer dev:mig_safe"}
        svc.handle(
            "PUT",
            "/v1/budget/current",
            hdr,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 1500000,
                "currency": "INR",
                "opening_allocated_minor": 1500000,
                "future_variable_essentials_minor": 200000,
            },
        )
        svc.handle(
            "POST",
            "/v1/transactions",
            hdr,
            {
                "transaction_id": "tx-inr-1",
                "effective_at": "2026-11-05T12:00:00+05:30",
                "tx_type": "expense",
                "amount_minor": 25000,
                "currency": "INR",
                "description": "Kirana",
            },
        )

        # Unconfirmed currency switch must fail with 409 and leave INR ledger functional
        blocked = svc.handle(
            "PUT",
            "/v1/profile",
            hdr,
            {"country": "US", "currency": "USD", "timezone": "America/New_York"},
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.body["error"], "currency_migration_required")
        self.assertEqual(svc.handle("GET", "/v1/recommendations/tomorrow", hdr).status_code, 200)

        # Confirmed migration switches active ledger to USD while preserving INR records intact
        migrated = svc.handle(
            "PUT",
            "/v1/profile",
            hdr,
            {
                "country": "US",
                "currency": "USD",
                "timezone": "America/New_York",
                "confirm_currency_migration": True,
            },
        )
        self.assertEqual(migrated.status_code, 200)
        self.assertTrue(migrated.body["currency_migrated"])
        self.assertEqual(migrated.body["preserved_currencies"], ["INR"])

        # No USD budget yet -> 404 with preserved_currencies, never reinterpreting INR budget as USD
        usd_budget_get = svc.handle("GET", "/v1/budget/current", hdr)
        self.assertEqual(usd_budget_get.status_code, 404)
        self.assertEqual(usd_budget_get.body["preserved_currencies"], ["INR"])

        # Mismatched budget currency rejected
        bad_budget = svc.handle(
            "PUT",
            "/v1/budget/current",
            hdr,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 500000,
                "currency": "INR",
                "future_variable_essentials_minor": 100000,
            },
        )
        self.assertEqual(bad_budget.status_code, 400)

        # Initialize USD budget & USD tx
        self.assertEqual(
            svc.handle(
                "PUT",
                "/v1/budget/current",
                hdr,
                {
                    "period_start": "2026-11-01",
                    "period_end": "2026-11-30",
                    "initial_declared_income_minor": 400000,
                    "currency": "USD",
                    "opening_allocated_minor": 400000,
                    "future_variable_essentials_minor": 100000,
                },
            ).status_code,
            200,
        )
        usd_rec = svc.handle(
            "GET",
            "/v1/recommendations/tomorrow",
            hdr,
            as_of=datetime(2026, 11, 10, 12, 0, tzinfo=ZoneInfo("America/New_York")),
        )
        self.assertEqual(usd_rec.status_code, 200)
        self.assertEqual(usd_rec.body["currency"], "USD")

        # Export preserves all original INR records untouched
        exported = svc.handle("GET", "/v1/export", hdr).body["transactions"]
        self.assertEqual(len(exported), 1)
        self.assertEqual(exported[0]["currency"], "INR")
        self.assertEqual(exported[0]["amount_minor"], 25000)

        # Switching back to INR restores the preserved INR budget & ledger
        back = svc.handle(
            "PUT",
            "/v1/profile",
            hdr,
            {
                "country": "IN",
                "currency": "INR",
                "timezone": "Asia/Kolkata",
                "confirm_currency_migration": True,
            },
        )
        self.assertEqual(back.status_code, 200)
        self.assertEqual(svc.handle("GET", "/v1/budget/current", hdr).body["currency"], "INR")
        self.assertEqual(len(svc.handle("GET", "/v1/transactions", hdr).body["transactions"]), 1)

    def test_minor_units_and_dst_boundaries(self) -> None:
        self.assertEqual(minor_unit_factor("JPY"), 1)
        self.assertEqual(minor_unit_decimals("JPY"), 0)
        self.assertEqual(minor_unit_factor("BHD"), 1000)
        self.assertEqual(minor_unit_decimals("BHD"), 3)
        self.assertEqual(Money.from_major("1500", "JPY").amount_minor, 1500)
        self.assertEqual(Money.from_major("12.345", "KWD").amount_minor, 12345)

        # Verify US DST fall-back day (2026-11-01) local calendar boundary
        svc = SewaApiService(DevTokenVerifier(), repository=InMemorySewaRepository())
        hdr = {"Authorization": "Bearer dev:dst_user"}
        svc.handle(
            "PUT",
            "/v1/profile",
            hdr,
            {"country": "US", "currency": "USD", "timezone": "America/New_York"},
        )
        svc.handle(
            "PUT",
            "/v1/budget/current",
            hdr,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 300000,
                "currency": "USD",
                "opening_allocated_minor": 300000,
                "future_variable_essentials_minor": 50000,
            },
        )
        ny = ZoneInfo("America/New_York")
        # 2026-11-01 00:30 EDT (-04:00) vs 2026-11-01 23:30 EST (-05:00) both belong to Nov 1
        as_of_dst = datetime(2026, 11, 1, 23, 30, tzinfo=ny)
        rec = svc.handle("GET", "/v1/recommendations/tomorrow", hdr, as_of=as_of_dst)
        self.assertEqual(rec.status_code, 200)
        self.assertEqual(rec.body["as_of_date"], "2026-11-01")


class TestStage8aDeletionConcurrencyAndAsyncSecurity(unittest.TestCase):
    def test_deletion_cancels_inflight_training_and_blocks_zombie_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store1 = ForecastModelStore(cache_dir=tmp)
            hist = [DailyObservation(date(2026, 1, 1) + timedelta(days=i), True, 1000 + i * 10, 0) for i in range(25)]
            m1, _, hit1 = store1.get_or_train("race_user", hist, currency="INR")
            self.assertIsNotNone(m1)
            self.assertFalse(hit1)

            hist2 = hist + [DailyObservation(date(2026, 1, 26), True, 1500, 0)]
            orig_fit = store1._fit_artifact
            started = threading.Event()
            proceed = threading.Event()

            def slow_fit(*args, **kwargs):
                started.set()
                proceed.wait(timeout=3.0)
                return orig_fit(*args, **kwargs)

            store1._fit_artifact = slow_fit  # type: ignore[method-assign]
            store1.get_or_train("race_user", hist2, allow_background=True, currency="INR")
            self.assertTrue(started.wait(timeout=3.0))

            # Delete/invalidate while background fit is mid-execution
            store1.invalidate("race_user")
            proceed.set()
            store1.wait_for_background_jobs(timeout=5.0)

            self.assertEqual(store1._artifacts, {})
            self.assertEqual(store1.list_versions("race_user", currency="INR"), [])
            self.assertEqual(list(Path(tmp).glob("*.joblib")), [])

            # Simulated second service instance sharing cache_dir must not load deleted user's model
            store2 = ForecastModelStore(cache_dir=tmp)
            self.assertIsNone(store2._load_from_disk("race_user", "flexible_spend_minor", currency="INR"))

    def test_old_session_revoked_and_cannot_reconstruct_deleted_account(self) -> None:
        verifier = _ClaimsStubVerifier()
        now = int(time.time())
        verifier.register("old-tok", "del_user", issued_at=now - 60)
        verifier.register("fresh-tok", "del_user", issued_at=now + 60)

        svc = SewaApiService(verifier, repository=InMemorySewaRepository())
        old_hdr = {"Authorization": "Bearer old-tok"}
        svc.handle(
            "PUT",
            "/v1/budget/current",
            old_hdr,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 1000000,
                "future_variable_essentials_minor": 100000,
            },
        )
        del_res = svc.handle("DELETE", "/v1/account", old_hdr)
        self.assertEqual(del_res.status_code, 200)
        self.assertIn("del_user", verifier.revoked_uids)

        # Old token issued prior to deletion is rejected with 401
        self.assertEqual(svc.handle("GET", "/v1/profile", old_hdr).status_code, 401)
        self.assertEqual(svc.handle("PUT", "/v1/budget/current", old_hdr, {}).status_code, 401)

        # Even with a token lacking iat or post-delete, GET/POST secondary endpoints never resurrect user
        svc2 = SewaApiService(DevTokenVerifier(), repository=svc._repo)
        ghost_hdr = {"Authorization": "Bearer dev:del_user"}
        self.assertEqual(svc2.handle("GET", "/v1/profile", ghost_hdr).status_code, 404)
        self.assertEqual(svc2.handle("POST", "/v1/consent", ghost_hdr, {"research_sharing_granted": True}).status_code, 404)
        self.assertEqual(svc2.handle("POST", "/v1/days/confirm-zero", ghost_hdr, {"date": "2026-11-05"}).status_code, 404)
        self.assertIsNone(svc._repo.get_user("del_user"))

    def test_firestore_rules_block_all_client_writes_and_async_handlers_do_not_block_event_loop(self) -> None:
        rules = (TESTS_DIR.parent / "firestore.rules").read_text(encoding="utf-8")
        for col in ("users", "budget_periods", "transactions", "obligations", "consents"):
            self.assertNotIn(f"allow create: if isOwner(uid)", rules)
            self.assertIn("allow write: if false;", rules)

        import httpx

        class _SlowService(SewaApiService):
            def handle(self, *args, **kwargs):
                path = kwargs.get("path") or (args[1] if len(args) > 1 else "")
                if path == "/v1/budget/current":
                    time.sleep(0.25)
                return super().handle(*args, **kwargs)

        app = create_app(service=_SlowService(DevTokenVerifier(), InMemorySewaRepository()))

        async def _measure() -> tuple[float, int, int]:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                slow_task = asyncio.create_task(
                    client.get("/v1/budget/current", headers={"Authorization": "Bearer dev:u1"})
                )
                await asyncio.sleep(0.02)
                t0 = time.perf_counter()
                health_res = await client.get("/v1/health")
                health_ms = (time.perf_counter() - t0) * 1000.0
                slow_res = await slow_task
                return health_ms, health_res.status_code, slow_res.status_code

        health_ms, health_code, slow_code = asyncio.run(_measure())
        self.assertEqual(health_code, 200)
        self.assertEqual(slow_code, 404)
        # Offloading to worker executor ensures /v1/health is not blocked for the 250ms sleep
        self.assertLess(health_ms, 120.0)

        # Verify bounded rate-limiter LRU eviction and payload ceiling
        limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=60.0, max_keys=3)
        for k in ("k1", "k2", "k3", "k4"):
            limiter.allow(k, now=100.0)
        self.assertLessEqual(len(limiter._hits), 3)
        self.assertGreater(MAX_REQUEST_BODY_BYTES, 0)


if __name__ == "__main__":
    unittest.main()
