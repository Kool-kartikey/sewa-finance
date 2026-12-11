"""FastAPI adapter for the framework-independent SewaApiService."""

import os
from typing import Any, Optional

from sewa_finance.api.firebase_init import ensure_firebase_app
from sewa_finance.api.repository import FirestoreSewaRepository, InMemorySewaRepository, SewaRepository
from sewa_finance.api.service import AuthError, SewaApiService, TokenVerifier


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

    def verify_token(self, token: str) -> str:
        try:
            decoded = self._fb_auth.verify_id_token(token)
            uid = str(decoded.get("uid", "")).strip()
            if not uid:
                raise AuthError("Token missing uid claim.")
            return uid
        except AuthError:
            raise
        except Exception as exc:  # pragma: no cover - external SDK error path
            raise AuthError(f"Firebase token verification failed: {exc}") from exc


def build_default_verifier() -> TokenVerifier:
    """Select token verifier from SEWA_AUTH_MODE (defaults to dev in local)."""
    mode = os.environ.get("SEWA_AUTH_MODE", "dev").strip().lower()
    if mode == "firebase":
        return FirebaseTokenVerifier()
    if mode == "dev":
        if os.environ.get("SEWA_ENV", "development").strip().lower() == "production":
            raise RuntimeError("DevTokenVerifier cannot be used when SEWA_ENV=production.")
        return DevTokenVerifier()
    raise RuntimeError(f"Unsupported SEWA_AUTH_MODE: {mode!r}")


def build_default_repository() -> SewaRepository:
    """Select persistence backend from SEWA_STORAGE_MODE (defaults to memory in local)."""
    mode = os.environ.get("SEWA_STORAGE_MODE", "memory").strip().lower()
    if mode == "firestore":
        return FirestoreSewaRepository()
    if mode == "memory":
        return InMemorySewaRepository()
    raise RuntimeError(f"Unsupported SEWA_STORAGE_MODE: {mode!r}")


def create_app(service: Optional[SewaApiService] = None) -> Any:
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

    async def _dispatch(
        request: Request,
        method: str,
        path: str,
        payload: Optional[dict[str, Any]] = None,
        force_model_outage: bool = False,
    ) -> Response:
        headers = {k: v for k, v in request.headers.items()}
        if payload is None and method in {"POST", "PUT", "PATCH"}:
            raw = await request.body()
            if raw:
                payload = await request.json()
        res = svc.handle(
            method=method,
            path=path,
            headers=headers,
            payload=payload,
            force_model_outage=force_model_outage,
        )
        if res.content_type == "text/csv":
            return Response(content=str(res.body), status_code=res.status_code, media_type="text/csv")
        return JSONResponse(content=res.body, status_code=res.status_code)

    @app.get("/v1/health")
    async def health(request: Request) -> Response:
        return await _dispatch(request, "GET", "/v1/health")

    @app.put("/v1/budget/current")
    async def put_budget(request: Request) -> Response:
        return await _dispatch(request, "PUT", "/v1/budget/current")

    @app.get("/v1/budget/current")
    async def get_budget(request: Request) -> Response:
        return await _dispatch(request, "GET", "/v1/budget/current")

    @app.post("/v1/transactions")
    async def post_transaction(request: Request) -> Response:
        return await _dispatch(request, "POST", "/v1/transactions")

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

    @app.get("/v1/recommendations/tomorrow")
    async def get_recommendation(request: Request) -> Response:
        return await _dispatch(request, "GET", "/v1/recommendations/tomorrow")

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

    @app.delete("/v1/account")
    async def delete_account(request: Request) -> Response:
        return await _dispatch(request, "DELETE", "/v1/account")

    return app


def get_asgi_app() -> Any:
    """Lazy ASGI entrypoint for uvicorn (e.g. sewa_finance.api.fastapi_app:get_asgi_app --factory)."""
    return create_app()
