"""Phase 5 local HTTP + SewaApiService load and latency benchmark (CPU, zero cloud cost)."""

from __future__ import annotations

import json
import math
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from sewa_finance.api.fastapi_app import DevTokenVerifier
from sewa_finance.api.service import SewaApiService


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return sorted_vals[idx]


def _make_handler(svc: SewaApiService) -> type[BaseHTTPRequestHandler]:
    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def _handle(self, method: str) -> None:
            parsed = urlparse(self.path)
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b""
            payload = json.loads(raw.decode("utf-8")) if raw else {}
            if parsed.path == "/v1/export":
                qs = parse_qs(parsed.query)
                payload = {"format": qs.get("format", ["json"])[0]}
            headers = {k: v for k, v in self.headers.items()}
            res = svc.handle(method=method, path=parsed.path, headers=headers, payload=payload)
            body_bytes = (
                res.body.encode("utf-8")
                if isinstance(res.body, str)
                else json.dumps(res.body).encode("utf-8")
            )
            self.send_response(res.status_code)
            self.send_header("Content-Type", res.content_type)
            self.send_header("Content-Length", str(len(body_bytes)))
            self.end_headers()
            self.wfile.write(body_bytes)

        def do_GET(self) -> None:  # noqa: N802
            self._handle("GET")

        def do_PUT(self) -> None:  # noqa: N802
            self._handle("PUT")

        def do_POST(self) -> None:  # noqa: N802
            self._handle("POST")

    return _Handler


def _http_json(url: str, method: str, token: str | None = None, payload: dict | None = None) -> tuple[int, float]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=5) as resp:
        resp.read()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return resp.status, elapsed_ms


def main() -> None:
    svc = SewaApiService(DevTokenVerifier())
    server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(svc))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    tok = "dev:bench_user"
    ist = ZoneInfo("Asia/Kolkata")
    start_dt = datetime(2026, 11, 1, 10, 0, tzinfo=ist)

    try:
        # 1. Seed budget + 20 transactions
        status, _ = _http_json(
            f"{base}/v1/budget/current",
            "PUT",
            tok,
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "initial_declared_income_minor": 3000000,
                "future_variable_essentials_minor": 400000,
            },
        )
        assert status == 200

        tx_latencies: list[float] = []
        for i in range(30):
            dt = start_dt + timedelta(days=i % 15)
            st, ms = _http_json(
                f"{base}/v1/transactions",
                "POST",
                tok,
                {
                    "transaction_id": f"tx_{i}",
                    "effective_at": dt.isoformat(),
                    "tx_type": "income" if i == 0 else "expense",
                    "amount_minor": 3000000 if i == 0 else 25000,
                    "category_id": "salary" if i == 0 else "groceries",
                    "essential_flag": i == 0,
                    "idempotency_key": f"idem-{i}",
                },
            )
            assert st == 201
            tx_latencies.append(ms)

        # 2. Warm recommendation (includes SLSQP rolling-horizon optimizer)
        rec_latencies: list[float] = []
        for _ in range(50):
            st, ms = _http_json(f"{base}/v1/recommendations/tomorrow", "GET", tok)
            assert st == 200
            rec_latencies.append(ms)

        # 3. Warm forecasts
        fc_latencies: list[float] = []
        for _ in range(50):
            st, ms = _http_json(f"{base}/v1/forecasts", "GET", tok)
            assert st == 200
            fc_latencies.append(ms)

        # 4. CSV export
        exp_latencies: list[float] = []
        for _ in range(30):
            st, ms = _http_json(f"{base}/v1/export?format=csv", "GET", tok)
            assert st == 200
            exp_latencies.append(ms)

        for name, vals in [
            ("POST /v1/transactions", tx_latencies),
            ("GET /v1/recommendations/tomorrow", rec_latencies),
            ("GET /v1/forecasts", fc_latencies),
            ("GET /v1/export?format=csv", exp_latencies),
        ]:
            s = sorted(vals)
            print(
                f"{name:34s} n={len(s):3d} "
                f"p50={_percentile(s, 50):6.2f}ms "
                f"p95={_percentile(s, 95):6.2f}ms "
                f"p99={_percentile(s, 99):6.2f}ms "
                f"max={s[-1]:6.2f}ms"
            )
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
