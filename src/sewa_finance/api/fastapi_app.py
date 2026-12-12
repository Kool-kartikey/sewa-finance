"""FastAPI adapter for the framework-independent SewaApiService."""

import asyncio
import hashlib
import json
import os
import threading
import time
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional

from sewa_finance.api.firebase_init import ensure_firebase_app
from sewa_finance.api.repository import FirestoreSewaRepository, InMemorySewaRepository, SewaRepository
from sewa_finance.api.service import AuthError, SewaApiService, TokenClaims, TokenVerifier

_VALID_ENVS = frozenset({"development", "test", "staging", "production"})
MAX_REQUEST_BODY_BYTES = 1_048_576  # 1 MiB ceiling to prevent payload OOM


def get_sewa_env() -> str:
    """Return validated SEWA_ENV, failing closed on unrecognized values."""
    env = os.environ.get("SEWA_ENV", "development").strip().lower()
    if env not in _VALID_ENVS:
        raise RuntimeError(f"Unsupported SEWA_ENV: {env!r}")
    return env


class DevTokenVerifier:
    """Local-only bearer token verifier for zero-cost development & staging.

    Accepts either an explicit static token map or ``dev:<uid>`` tokens when
    ``SEWA_AUTH_MODE=dev``. Never use in production.
    """

    def __init__(self, static_tokens: Optional[dict[str, str]] = None) -> None:
        self._tokens = dict(static_tokens or {})

    def verify_token(self, token: str) -> str:
        if token in self._tokens:
            return self._tokens[token]
        if token.startswith("dev:") and len(token) > 4:
            uid = token[4:].strip()
            if uid:
                return uid
        raise AuthError("Invalid or unverified token.")


class FirebaseTokenVerifier:
    """Firebase ID token verifier using firebase_admin (optional dependency)."""

    def __init__(self) -> None:
        from firebase_admin import auth as fb_auth  # type: ignore[import-untyped]

        ensure_firebase_app()
        self._fb_auth = fb_auth

    def verify_token_claims(self, token: str) -> TokenClaims:
        try:
            decoded = self._fb_auth.verify_id_token(token, check_revoked=True)
            uid = str(decoded.get("uid", "")).strip()
            if not uid:
                raise AuthError("Token missing uid claim.")
            raw_iat = decoded.get("iat")
            iat = int(raw_iat) if isinstance(raw_iat, (int, float)) else None
            return TokenClaims(uid=uid, issued_at=iat)
        except AuthError:
            raise
        except Exception as exc:  # pragma: no cover - external SDK error path
            raise AuthError(f"Firebase token verification failed: {exc}") from exc

    def verify_token(self, token: str) -> str:
        return self.verify_token_claims(token).uid

    def revoke_user(self, uid: str) -> None:
        try:
            self._fb_auth.revoke_refresh_tokens(uid)
        except Exception:  # pragma: no cover - best-effort revocation if user already deleted
            pass


def build_default_verifier() -> TokenVerifier:
    """Select token verifier from SEWA_AUTH_MODE, failing closed in production."""
    env = get_sewa_env()
    raw_mode = os.environ.get("SEWA_AUTH_MODE")
    if env == "production":
        if raw_mode is None or raw_mode.strip().lower() != "firebase":
            raise RuntimeError("Production requires explicit SEWA_AUTH_MODE=firebase.")
        return FirebaseTokenVerifier()

    mode = (raw_mode or "dev").strip().lower()
    if mode == "firebase":
        return FirebaseTokenVerifier()
    if mode == "dev":
        return DevTokenVerifier()
    raise RuntimeError(f"Unsupported SEWA_AUTH_MODE: {mode!r}")


def build_default_repository() -> SewaRepository:
    """Select persistence backend from SEWA_STORAGE_MODE, failing closed in production."""
    env = get_sewa_env()
    raw_mode = os.environ.get("SEWA_STORAGE_MODE")
    if env == "production":
        if raw_mode is None or raw_mode.strip().lower() != "firestore":
            raise RuntimeError("Production requires explicit SEWA_STORAGE_MODE=firestore.")
        return FirestoreSewaRepository()

    mode = (raw_mode or "memory").strip().lower()
    if mode == "firestore":
        return FirestoreSewaRepository()
    if mode == "memory":
        return InMemorySewaRepository()
    raise RuntimeError(f"Unsupported SEWA_STORAGE_MODE: {mode!r}")


class SlidingWindowRateLimiter:
    """Thread-safe bounded-memory per-client sliding-window rate limiter."""

    def __init__(
        self,
        max_requests: int = 120,
        window_seconds: float = 60.0,
        max_keys: int = 4096,
    ) -> None:
        if max_requests <= 0 or window_seconds <= 0 or max_keys <= 0:
            raise ValueError("max_requests, window_seconds, and max_keys must be positive.")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> tuple[bool, int]:
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            q = self._hits.get(key)
            if q is None:
                q = deque()
                self._hits[key] = q
            else:
                self._hits.move_to_end(key)
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (ts - q[0])) + 1)
                return False, retry_after
            q.append(ts)
            if len(self._hits) > self.max_keys:
                stale = [k for k, vals in self._hits.items() if not vals or vals[-1] <= cutoff]
                for k in stale:
                    self._hits.pop(k, None)
                while len(self._hits) > self.max_keys:
                    self._hits.popitem(last=False)
            return True, 0


def build_default_rate_limiter() -> SlidingWindowRateLimiter:
    """Configure API rate limiter from SEWA_RATE_LIMIT_PER_MIN."""
    env = get_sewa_env()
    raw = os.environ.get("SEWA_RATE_LIMIT_PER_MIN", "120").strip()
    try:
        limit = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"Invalid SEWA_RATE_LIMIT_PER_MIN: {raw!r}") from exc
    if limit <= 0:
        raise RuntimeError(f"SEWA_RATE_LIMIT_PER_MIN must be > 0 (got {limit}) in {env}.")
    return SlidingWindowRateLimiter(max_requests=limit, window_seconds=60.0)


def create_app(
    service: Optional[SewaApiService] = None,
    rate_limiter: Optional[SlidingWindowRateLimiter] = None,
) -> Any:
    """Create a FastAPI application wrapping SewaApiService."""
    try:
        from fastapi import FastAPI, Query, Request
        from fastapi.middleware.cors import CORSMiddleware
        from fastapi.responses import JSONResponse, Response
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "FastAPI is required to run the ASGI app. Install with: pip install 'sewa-finance[api]'"
        ) from exc

    svc = service or SewaApiService(build_default_verifier(), repository=build_default_repository())
    limiter = rate_limiter or build_default_rate_limiter()
    max_workers = max(1, min(32, int(os.environ.get("SEWA_MAX_WORKERS", "8"))))
    max_concurrent = max(1, min(128, int(os.environ.get("SEWA_MAX_CONCURRENT_REQUESTS", "32"))))
    worker_pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="sewa-api-worker")
    concurrency_sem = asyncio.Semaphore(max_concurrent)
    app = FastAPI(title="S.E.W.A. Finance API", version="1.0.0")

    cors_raw = os.environ.get(
        "SEWA_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,https://sewa-finance.web.app,https://sewa-finance.firebaseapp.com",
    )
    cors_origins = [o.strip() for o in cors_raw.split(",") if o.strip()]
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )

    def _client_host(request: Request) -> str:
        xff = request.headers.get("x-forwarded-for", "").strip()
        if xff:
            return xff.split(",")[0].strip() or "unknown"
        return request.client.host if request.client else "unknown"

    def _rate_limit_key(request: Request) -> str:
        host = _client_host(request)
        auth = request.headers.get("authorization", "")
        if auth.startswith("Bearer "):
            tok_hash = hashlib.sha256(auth[7:].encode("utf-8")).hexdigest()[:16]
            return f"{host}:{tok_hash}"
        return f"{host}:anon"

    async def _dispatch(
        request: Request,
        method: str,
        path: str,
        payload: Optional[dict[str, Any]] = None,
        force_model_outage: bool = False,
    ) -> Response:
        if path != "/v1/health":
            allowed, retry_after = limiter.allow(_rate_limit_key(request))
            if not allowed:
                return JSONResponse(
                    content={"error": "rate_limit_exceeded"},
                    status_code=429,
                    headers={"Retry-After": str(retry_after)},
                )
        headers = {k: v for k, v in request.headers.items()}
        if payload is None and method in {"POST", "PUT", "PATCH"}:
            raw = await request.body()
            if len(raw) > MAX_REQUEST_BODY_BYTES:
                return JSONResponse(content={"error": "payload_too_large"}, status_code=413)
            if raw:
                try:
                    parsed = json.loads(raw)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    return JSONResponse(content={"error": "invalid_json"}, status_code=400)
                if not isinstance(parsed, dict):
                    return JSONResponse(content={"error": "invalid_json_object"}, status_code=400)
                payload = parsed
        loop = asyncio.get_running_loop()
        async with concurrency_sem:
            res = await loop.run_in_executor(
                worker_pool,
                lambda: svc.handle(
                    method=method,
                    path=path,
                    headers=headers,
                    payload=payload,
                    force_model_outage=force_model_outage,
                ),
            )
        if res.content_type == "text/csv":
            return Response(content=str(res.body), status_code=res.status_code, media_type="text/csv")
        return JSONResponse(content=res.body, status_code=res.status_code)

    @app.get("/v1/health")
    async def health(request: Request) -> Response:
        return await _dispatch(request, "GET", "/v1/health")

    @app.get("/v1/profile")
    async def get_profile(request: Request) -> Response:
        return await _dispatch(request, "GET", "/v1/profile")

    @app.put("/v1/profile")
    async def put_profile(request: Request) -> Response:
        return await _dispatch(request, "PUT", "/v1/profile")

    @app.post("/v1/categorize/suggest")
    async def suggest_category(request: Request) -> Response:
        return await _dispatch(request, "POST", "/v1/categorize/suggest")

    @app.post("/v1/categorize/overrides")
    async def save_category_override(request: Request) -> Response:
        return await _dispatch(request, "POST", "/v1/categorize/overrides")

    @app.put("/v1/budget/current")
    async def put_budget(request: Request) -> Response:
        return await _dispatch(request, "PUT", "/v1/budget/current")

    @app.get("/v1/budget/current")
    async def get_budget(request: Request) -> Response:
        return await _dispatch(request, "GET", "/v1/budget/current")

    @app.post("/v1/transactions")
    async def post_transaction(request: Request) -> Response:
        return await _dispatch(request, "POST", "/v1/transactions")

    @app.post("/v1/transactions/import/preview")
    async def post_transactions_import_preview(request: Request) -> Response:
        return await _dispatch(request, "POST", "/v1/transactions/import/preview")

    @app.post("/v1/transactions/import/commit")
    async def post_transactions_import_commit(request: Request) -> Response:
        return await _dispatch(request, "POST", "/v1/transactions/import/commit")

    @app.get("/v1/transactions")
    async def get_transactions(request: Request) -> Response:
        return await _dispatch(request, "GET", "/v1/transactions")

    @app.patch("/v1/transactions/{tx_id}")
    async def patch_transaction(tx_id: str, request: Request) -> Response:
        return await _dispatch(request, "PATCH", f"/v1/transactions/{tx_id}")

    @app.delete("/v1/transactions/{tx_id}")
    async def delete_transaction(tx_id: str, request: Request) -> Response:
        return await _dispatch(request, "DELETE", f"/v1/transactions/{tx_id}")

    @app.post("/v1/obligations")
    async def post_obligation(request: Request) -> Response:
        return await _dispatch(request, "POST", "/v1/obligations")

    @app.get("/v1/obligations")
    async def get_obligations(request: Request) -> Response:
        return await _dispatch(request, "GET", "/v1/obligations")

    @app.patch("/v1/obligations/{ob_id}")
    async def patch_obligation(ob_id: str, request: Request) -> Response:
        return await _dispatch(request, "PATCH", f"/v1/obligations/{ob_id}")

    @app.post("/v1/reconcile")
    async def post_reconcile(request: Request) -> Response:
        return await _dispatch(request, "POST", "/v1/reconcile")

    @app.get("/v1/recommendations/tomorrow")
    async def get_recommendation(
        request: Request,
        policy: Optional[str] = Query(default=None),
        force_model_outage: bool = Query(default=False),
    ) -> Response:
        payload = {"policy": policy} if policy is not None else None
        return await _dispatch(
            request,
            "GET",
            "/v1/recommendations/tomorrow",
            payload=payload,
            force_model_outage=force_model_outage,
        )

    @app.get("/v1/forecasts")
    async def get_forecasts(
        request: Request,
        force_model_outage: bool = Query(default=False),
    ) -> Response:
        return await _dispatch(request, "GET", "/v1/forecasts", force_model_outage=force_model_outage)

    @app.get("/v1/export")
    async def export_data(
        request: Request,
        format: str = Query(default="json"),
    ) -> Response:
        return await _dispatch(request, "GET", "/v1/export", payload={"format": format})

    @app.post("/v1/consent")
    async def post_consent(request: Request) -> Response:
        return await _dispatch(request, "POST", "/v1/consent")

    @app.post("/v1/days/confirm-zero")
    async def post_confirm_zero_day(request: Request) -> Response:
        return await _dispatch(request, "POST", "/v1/days/confirm-zero")

    @app.delete("/v1/account")
    async def delete_account(request: Request) -> Response:
        return await _dispatch(request, "DELETE", "/v1/account")

    return app


def get_asgi_app() -> Any:
    """Lazy ASGI entrypoint for uvicorn (e.g. sewa_finance.api.fastapi_app:get_asgi_app --factory)."""
    return create_app()
