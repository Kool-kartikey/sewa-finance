"""Persistence & container-restart tests for FirestoreSewaRepository and SewaApiService."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = TESTS_DIR.parent / "src"
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(TESTS_DIR))

import unittest

from fixtures.scenarios import ist_dt

from sewa_finance.api import AuthError, FirestoreSewaRepository, SewaApiService
from sewa_finance.api.fastapi_app import build_default_repository


class _FakeSnap:
    def __init__(self, doc_ref: _FakeDocRef, data: dict | None) -> None:
        self.reference = doc_ref
        self._data = dict(data) if data is not None else None
        self.exists = data is not None

    def to_dict(self) -> dict | None:
        return dict(self._data) if self._data is not None else None


class _FakeDocRef:
    def __init__(self, store: dict, path: tuple[str, ...]) -> None:
        self._store = store
        self._path = path

    def collection(self, name: str) -> _FakeCollectionRef:
        return _FakeCollectionRef(self._store, self._path + (name,))

    def get(self) -> _FakeSnap:
        return _FakeSnap(self, self._store.get(self._path))

    def set(self, data: dict) -> None:
        self._store[self._path] = dict(data)

    def delete(self) -> None:
        self._store.pop(self._path, None)


class _FakeCollectionRef:
    def __init__(self, store: dict, prefix: tuple[str, ...]) -> None:
        self._store = store
        self._prefix = prefix

    def document(self, doc_id: str | None = None) -> _FakeDocRef:
        did = doc_id or uuid.uuid4().hex
        return _FakeDocRef(self._store, self._prefix + (did,))

    def stream(self) -> list[_FakeSnap]:
        plen = len(self._prefix)
        out = []
        for path, data in list(self._store.items()):
            if len(path) == plen + 1 and path[:plen] == self._prefix:
                out.append(_FakeSnap(_FakeDocRef(self._store, path), data))
        return out


class _FakeFirestoreClient:
    def __init__(self) -> None:
        self._store: dict[tuple[str, ...], dict] = {}

    def collection(self, name: str) -> _FakeCollectionRef:
        return _FakeCollectionRef(self._store, (name,))


class _StubVerifier:
    def verify_token(self, token: str) -> str:
        mapping = {"tok-alice": "alice", "tok-bob": "bob"}
        if token not in mapping:
            raise AuthError("Invalid token")
        return mapping[token]


class TestRepositoryPersistence(unittest.TestCase):
    def test_firestore_repo_survives_simulated_restart_and_deletes_cleanly(self) -> None:
        fake_db = _FakeFirestoreClient()
        h_alice = {"Authorization": "Bearer tok-alice"}
        h_bob = {"Authorization": "Bearer tok-bob"}

        # Instance 1 writes state
        svc1 = SewaApiService(_StubVerifier(), repository=FirestoreSewaRepository(fake_db))
        self.assertEqual(
            svc1.handle(
                "PUT",
                "/v1/budget/current",
                h_alice,
                {
                    "period_start": "2026-11-01",
                    "period_end": "2026-11-30",
                    "initial_declared_income_minor": 1500000,
                    "future_variable_essentials_minor": 200000,
                },
            ).status_code,
            200,
        )
        self.assertEqual(
            svc1.handle(
                "POST",
                "/v1/transactions",
                h_alice,
                {
                    "transaction_id": "tx_1",
                    "effective_at": ist_dt(2026, 11, 1, 10).isoformat(),
                    "tx_type": "income",
                    "amount_minor": 1500000,
                    "description": "=SUM(A1:A2)",
                },
            ).status_code,
            201,
        )
        self.assertEqual(
            svc1.handle(
                "POST",
                "/v1/transactions",
                h_alice,
                {
                    "transaction_id": "tx_2",
                    "effective_at": ist_dt(2026, 11, 5, 12).isoformat(),
                    "tx_type": "expense",
                    "amount_minor": 350000,
                    "essential_flag": True,
                },
            ).status_code,
            201,
        )
        self.assertEqual(
            svc1.handle(
                "POST",
                "/v1/obligations",
                h_alice,
                {
                    "obligation_id": "ob_rent",
                    "due_date": "2026-11-25",
                    "amount_minor": 300000,
                },
            ).status_code,
            201,
        )
        self.assertEqual(
            svc1.handle("POST", "/v1/consent", h_alice, {"research_sharing_granted": True}).status_code,
            200,
        )

        # Simulate container restart with a brand-new SewaApiService against the same Firestore store
        svc2 = SewaApiService(_StubVerifier(), repository=FirestoreSewaRepository(fake_db))
        rec = svc2.handle(
            "GET",
            "/v1/recommendations/tomorrow",
            h_alice,
            as_of=ist_dt(2026, 11, 10, 20),
        )
        self.assertEqual(rec.status_code, 200)
        self.assertEqual(rec.body["deterministic_cap_minor"], 17500)

        # Bob has no access to Alice's persisted budget or transactions
        self.assertEqual(svc2.handle("GET", "/v1/budget/current", h_bob).status_code, 404)
        self.assertEqual(svc2.handle("GET", "/v1/transactions", h_bob).body["transactions"], [])

        # CSV export remains formula-safe after reload
        exp = svc2.handle("GET", "/v1/export", h_alice, {"format": "csv"})
        self.assertEqual(exp.status_code, 200)
        self.assertIn("'=SUM(A1:A2)", exp.body)

        # Account deletion removes Alice's persisted data completely (including audit logs & idempotency)
        del_res = svc2.handle("DELETE", "/v1/account", h_alice)
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(svc2.handle("GET", "/v1/budget/current", h_alice).status_code, 404)
        self.assertEqual(svc2.handle("GET", "/v1/transactions", h_alice).body["transactions"], [])
        self.assertEqual(FirestoreSewaRepository(fake_db).list_audit_logs("alice"), [])
        self.assertEqual(fake_db._store, {})

    def test_unsupported_storage_mode_rejected(self) -> None:
        with mock.patch.dict(os.environ, {"SEWA_STORAGE_MODE": "sqlite_invalid"}):
            with self.assertRaises(RuntimeError):
                build_default_repository()


if __name__ == "__main__":
    unittest.main()
