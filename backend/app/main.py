"""FastAPI application factory, lifespan management, and global error handlers."""

from contextlib import asynccontextmanager
import logging
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.runner import RunRunner, SyntheticDemoRunner
from app.api.runs import router as runs_router
from app.api.schemas import ErrorDetail, ErrorResponse
from app.config import Settings
from app.security import SecurityHeadersMiddleware, TokenVerifier, build_token_verifier
from app.storage.interfaces import RunStore
from app.storage.memory import InMemoryRunStore
from app.storage.supabase import SupabaseRunStore

logger = logging.getLogger(__name__)

_HTTP_422 = getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422)

_STATUS_CODE_MAP: dict[int, str] = {
    status.HTTP_400_BAD_REQUEST: "bad_request",
    status.HTTP_401_UNAUTHORIZED: "unauthorized",
    status.HTTP_403_FORBIDDEN: "forbidden",
    status.HTTP_404_NOT_FOUND: "not_found",
    status.HTTP_409_CONFLICT: "conflict",
    _HTTP_422: "validation_error",
    status.HTTP_503_SERVICE_UNAVAILABLE: "service_unavailable",
}


def _build_store(settings: Settings) -> RunStore:
    if settings.storage_backend == "memory":
        return InMemoryRunStore(max_buffer_size=settings.max_event_buffer_size)
    if not settings.supabase_url or settings.supabase_secret_key is None:
        raise ValueError(
            "SUPABASE_URL and SUPABASE_SECRET_KEY must be configured when STORAGE_BACKEND=supabase."
        )
    return SupabaseRunStore(
        supabase_url=settings.supabase_url,
        supabase_secret_key=settings.supabase_secret_key.get_secret_value(),
        max_buffer_size=settings.max_event_buffer_size,
    )


def create_app(
    settings: Settings | None = None,
    *,
    store: RunStore | None = None,
    runner: RunRunner | None = None,
    verifier: TokenVerifier | None = None,
) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    resolved_settings = settings or Settings()
    resolved_store = store or _build_store(resolved_settings)
    resolved_runner = runner or SyntheticDemoRunner(
        store=resolved_store,
        step_delay_seconds=resolved_settings.synthetic_step_delay_seconds,
    )
    resolved_verifier = verifier or build_token_verifier(resolved_settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "MOKI backend starting (env=%s, storage=%s, store=%s)",
            resolved_settings.app_env,
            resolved_settings.storage_backend,
            type(resolved_store).__name__,
        )
        try:
            yield
        finally:
            await resolved_runner.shutdown()

    app = FastAPI(
        title="MOKI Backend",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.store = resolved_store
    app.state.runner = resolved_runner
    app.state.verifier = resolved_verifier

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Cache-Control",
            "Content-Type",
            "Last-Event-ID",
            "X-Moki-Dev-User",
        ],
        allow_private_network=resolved_settings.app_env in ("local", "test"),
    )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_: Request, exc: HTTPException) -> JSONResponse:
        code = _STATUS_CODE_MAP.get(exc.status_code, "http_error")
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        body = ErrorResponse(error=ErrorDetail(code=code, message=message))
        return JSONResponse(status_code=exc.status_code, content=body.model_dump())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        body = ErrorResponse(
            error=ErrorDetail(
                code="validation_error",
                message="Request validation failed.",
                details=jsonable_encoder(exc.errors()),
            )
        )
        return JSONResponse(
            status_code=_HTTP_422,
            content=body.model_dump(mode="json"),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error during request processing", exc_info=exc)
        body = ErrorResponse(
            error=ErrorDetail(
                code="internal_error",
                message="Internal server error.",
            )
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=body.model_dump(),
        )

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {
            "status": "ok",
            "env": resolved_settings.app_env,
            "storage": resolved_settings.storage_backend,
        }

    app.include_router(runs_router)
    return app
