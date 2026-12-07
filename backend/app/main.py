
"""FastAPI application factory, lifespan management, and global error handlers."""

from contextlib import asynccontextmanager
import logging
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agents.echo import EchoAgent
from app.agents.sage import SageAgent
from app.agents.scout import ScoutAgent
from app.api.agents import router as agents_router
from app.api.focus import router as focus_router
from app.api.notifications import router as notifications_router
from app.api.profile import router as profile_router
from app.api.runner import RunRunner, SyntheticDemoRunner
from app.api.runs import router as runs_router
from app.api.sunny import router as sunny_router
from app.api.workspace import router as workspace_router
from app.api.schemas import ErrorDetail, ErrorResponse
from app.config import Settings
from app.orchestration import MokiRunRunner
from app.orchestration.onboarding import OnboardingEngine
from app.orchestration.sunny_runner import SunnyRunner
from app.services.ai_provider import AIProviderService
from app.services.gmail_service import GmailNoticeService
from app.services.notifications import NotificationService
from app.services.progression import ProgressionService
from app.security import (
    MaxRequestBodyMiddleware,
    RateLimitMiddleware,
    RequestCorrelationMiddleware,
    SecurityHeadersMiddleware,
    TokenVerifier,
    build_token_verifier,
)
from app.storage.interfaces import NotificationStore, ProfileStore, ProgressionStore, RunStore, TaskRepository
from app.storage.tasks import InMemoryTaskRepository
from app.storage.memory import InMemoryRunStore
from app.storage.notifications import (
    InMemoryNotificationStore,
    SupabaseNotificationStore,
)
from app.storage.profiles import InMemoryProfileStore, SupabaseProfileStore
from app.storage.progression import InMemoryProgressionStore, SupabaseProgressionStore
from app.storage.supabase import SupabaseRunStore
from app.storage.workspace_supabase import SupabaseTaskRepository

logger = logging.getLogger(__name__)


class PrivateNetworkAccessMiddleware:
    def __init__(self, app, allowed_origins):
        self.app = app
        self.allowed_origins = allowed_origins

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        origin = headers.get(b"origin", b"").decode()
        requested = headers.get(
            b"access-control-request-private-network", b""
        ).lower()

        allow_private = (
            scope["method"] == "OPTIONS"
            and origin in self.allowed_origins
            and requested == b"true"
        )

        async def send_wrapper(message):
            if allow_private and message["type"] == "http.response.start":
                if not any(
                    k.lower() == b"access-control-allow-private-network"
                    for k, _ in message["headers"]
                ):
                    message["headers"].append(
                        (b"access-control-allow-private-network", b"true")
                    )
            await send(message)

        await self.app(scope, receive, send_wrapper)


_HTTP_422 = getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422)

_STATUS_CODE_MAP: dict[int, str] = {
    status.HTTP_400_BAD_REQUEST: "bad_request",
    status.HTTP_401_UNAUTHORIZED: "unauthorized",
    status.HTTP_403_FORBIDDEN: "forbidden",
    status.HTTP_404_NOT_FOUND: "not_found",
    status.HTTP_409_CONFLICT: "conflict",
    _HTTP_422: "validation_error",
    status.HTTP_502_BAD_GATEWAY: "bad_gateway",
    status.HTTP_503_SERVICE_UNAVAILABLE: "service_unavailable",
}


def _read_secret(value: object) -> str | None:
    if value is None:
        return None
    if hasattr(value, "get_secret_value"):
        return value.get_secret_value()
    if isinstance(value, str):
        return value
    return None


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


def _build_notification_store(settings: Settings) -> NotificationStore:
    if settings.storage_backend == "memory":
        return InMemoryNotificationStore()
    if not settings.supabase_url or settings.supabase_secret_key is None:
        raise ValueError(
            "SUPABASE_URL and SUPABASE_SECRET_KEY must be configured when STORAGE_BACKEND=supabase."
        )
    return SupabaseNotificationStore(
        supabase_url=settings.supabase_url,
        supabase_secret_key=settings.supabase_secret_key.get_secret_value(),
    )


def _build_profile_store(settings: Settings) -> ProfileStore:
    if settings.storage_backend == "memory":
        return InMemoryProfileStore()
    if not settings.supabase_url or settings.supabase_secret_key is None:
        raise ValueError(
            "SUPABASE_URL and SUPABASE_SECRET_KEY must be configured when STORAGE_BACKEND=supabase."
        )
    return SupabaseProfileStore(
        supabase_url=settings.supabase_url,
        supabase_secret_key=settings.supabase_secret_key.get_secret_value(),
    )


def _build_task_repository(settings: Settings) -> TaskRepository:
    if settings.storage_backend == "memory":
        return InMemoryTaskRepository()
    if not settings.supabase_url or settings.supabase_secret_key is None:
        raise ValueError(
            "SUPABASE_URL and SUPABASE_SECRET_KEY must be configured when STORAGE_BACKEND=supabase."
        )
    return SupabaseTaskRepository(
        supabase_url=settings.supabase_url,
        supabase_secret_key=settings.supabase_secret_key.get_secret_value(),
    )


def _build_progression_store(settings: Settings) -> ProgressionStore:
    if settings.storage_backend == "memory":
        return InMemoryProgressionStore()
    if not settings.supabase_url or settings.supabase_secret_key is None:
        raise ValueError(
            "SUPABASE_URL and SUPABASE_SECRET_KEY must be configured when STORAGE_BACKEND=supabase."
        )
    return SupabaseProgressionStore(
        supabase_url=settings.supabase_url,
        supabase_secret_key=settings.supabase_secret_key.get_secret_value(),
    )


def create_app(
    settings: Settings | None = None,
    *,
    store: RunStore | None = None,
    runner: RunRunner | None = None,
    verifier: TokenVerifier | None = None,
    notification_store: NotificationStore | None = None,
    profile_store: ProfileStore | None = None,
    task_repository: TaskRepository | None = None,
    progression_store: ProgressionStore | None = None,
) -> FastAPI:
    """Build and configure the FastAPI application instance."""

    resolved_settings = settings or Settings()
    resolved_store = store or _build_store(resolved_settings)
    if notification_store is not None:
        resolved_notification_store = notification_store
    elif isinstance(store, InMemoryRunStore):
        resolved_notification_store = InMemoryNotificationStore()
    else:
        resolved_notification_store = _build_notification_store(resolved_settings)

    if profile_store is not None:
        resolved_profile_store = profile_store
    elif isinstance(store, InMemoryRunStore):
        resolved_profile_store = InMemoryProfileStore()
    else:
        resolved_profile_store = _build_profile_store(resolved_settings)

    resolved_notification_service = NotificationService(
        notification_store=resolved_notification_store,
        run_store=resolved_store,
    )

    # One shared repository for Pip, Sunny, and workspace APIs.
    if task_repository is not None:
        resolved_task_repository = task_repository
    elif isinstance(store, InMemoryRunStore):
        resolved_task_repository = InMemoryTaskRepository()
    else:
        resolved_task_repository = _build_task_repository(resolved_settings)

    if progression_store is not None:
        resolved_progression_store = progression_store
    elif isinstance(store, InMemoryRunStore):
        resolved_progression_store = InMemoryProgressionStore()
    else:
        resolved_progression_store = _build_progression_store(resolved_settings)

    resolved_progression_service = ProgressionService(
        store=resolved_progression_store,
        task_repository=resolved_task_repository,
        profile_store=resolved_profile_store,
        notification_service=resolved_notification_service,
    )

    resolved_ai_provider = AIProviderService(
        groq_api_key=_read_secret(resolved_settings.groq_api_key),
        google_api_key=_read_secret(resolved_settings.google_api_key),
        groq_model=resolved_settings.groq_model,
        gemini_model=resolved_settings.gemini_model,
        timeout_seconds=resolved_settings.ai_timeout_seconds,
    )

    # Initialize Sunny with the shared repository, profile store, notifications, and AI provider.
    resolved_sunny_runner = SunnyRunner(
        task_repository=resolved_task_repository,
        notification_callback=resolved_notification_service.notify,
        profile_store=resolved_profile_store,
        ai_provider=resolved_ai_provider,
        notification_store=resolved_notification_store,
    )

    resolved_gmail_service = GmailNoticeService(
        client_id=resolved_settings.google_oauth_client_id,
        client_secret=_read_secret(resolved_settings.google_oauth_client_secret),
        redirect_uri=resolved_settings.google_gmail_redirect_uri,
        scope=resolved_settings.gmail_oauth_scopes,
    )

    resolved_onboarding_engine = OnboardingEngine(
        profile_store=resolved_profile_store,
        ai_provider=resolved_ai_provider,
    )

    resolved_scout_agent = ScoutAgent(
        tavily_api_key=_read_secret(resolved_settings.tavily_api_key),
        ai_provider=resolved_ai_provider,
        max_results=resolved_settings.tavily_max_results,
        timeout_seconds=resolved_settings.tavily_timeout_seconds,
    )

    resolved_echo_agent = EchoAgent(ai_provider=resolved_ai_provider)
    resolved_sage_agent = SageAgent(ai_provider=resolved_ai_provider)

    if runner is not None:
        resolved_runner = runner

    elif resolved_settings.app_env == "test":
        resolved_runner = SyntheticDemoRunner(
            store=resolved_store,
            step_delay_seconds=(
                resolved_settings.synthetic_step_delay_seconds
            ),
        )

    else:
        resolved_runner = MokiRunRunner(
            store=resolved_store,
            task_repository=resolved_task_repository,
            google_api_key=_read_secret(resolved_settings.google_api_key),
            ai_provider=resolved_ai_provider,
            scout_agent=resolved_scout_agent,
            echo_agent=resolved_echo_agent,
            sunny_runner=resolved_sunny_runner,
            profile_store=resolved_profile_store,
            max_specialist_retries=resolved_settings.max_specialist_retries,
            step_timeout_seconds=resolved_settings.orchestration_step_timeout_seconds,
            notification_callback=resolved_notification_service.notify,
        )

    resolved_verifier = verifier or build_token_verifier(
        resolved_settings
    )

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
            for candidate in (
                resolved_store,
                resolved_notification_store,
                resolved_profile_store,
                resolved_task_repository,
                resolved_progression_store,
                resolved_verifier,
            ):
                if hasattr(candidate, "aclose"):
                    await candidate.aclose()

    is_prod = resolved_settings.app_env == "production"
    app = FastAPI(
        title="MOKI Backend",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    app.state.settings = resolved_settings
    app.state.store = resolved_store
    app.state.notification_store = resolved_notification_store
    app.state.notification_service = resolved_notification_service
    app.state.profile_store = resolved_profile_store
    app.state.onboarding_engine = resolved_onboarding_engine
    app.state.task_repository = resolved_task_repository
    app.state.progression_store = resolved_progression_store
    app.state.progression_service = resolved_progression_service
    app.state.runner = resolved_runner
    app.state.sunny_runner = resolved_sunny_runner
    app.state.gmail_service = resolved_gmail_service
    app.state.ai_provider = resolved_ai_provider
    app.state.scout_agent = resolved_scout_agent
    app.state.echo_agent = resolved_echo_agent
    app.state.sage_agent = resolved_sage_agent
    app.state.verifier = resolved_verifier

    app.add_middleware(
        MaxRequestBodyMiddleware,
        max_body_bytes=resolved_settings.max_request_body_bytes,
    )
    if resolved_settings.rate_limit_enabled:
        app.add_middleware(
            RateLimitMiddleware,
            requests_per_minute=resolved_settings.rate_limit_requests_per_minute,
            ai_requests_per_minute=resolved_settings.rate_limit_ai_requests_per_minute,
        )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestCorrelationMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Cache-Control",
            "Content-Type",
            "Last-Event-ID",
            "X-Moki-Dev-User",
        ],
        allow_private_network=True,
    )

    app.add_middleware(
        PrivateNetworkAccessMiddleware,
        allowed_origins=resolved_settings.cors_origins,
    )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(
        _: Request,
        exc: HTTPException,
    ) -> JSONResponse:
        code = _STATUS_CODE_MAP.get(
            exc.status_code,
            "http_error",
        )

        message = (
            exc.detail
            if isinstance(exc.detail, str)
            else "Request failed."
        )

        body = ErrorResponse(
            error=ErrorDetail(
                code=code,
                message=message,
            )
        )

        return JSONResponse(
            status_code=exc.status_code,
            content=body.model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _: Request,
        exc: RequestValidationError,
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
    async def handle_unexpected_error(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        logger.exception(
            "Unhandled error during request processing",
            exc_info=exc,
        )

        body = ErrorResponse(
            error=ErrorDetail(
                code="internal_error",
                message="Internal server error.",
            )
        )

        headers: dict[str, str] = {}
        origin = request.headers.get("origin")
        if origin and origin in resolved_settings.cors_origins:
            headers["Access-Control-Allow-Origin"] = origin
            headers["Vary"] = "Origin"

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=body.model_dump(),
            headers=headers,
        )

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {
            "status": "ok",
            "env": resolved_settings.app_env,
            "storage": resolved_settings.storage_backend,
        }

    app.include_router(runs_router)
    app.include_router(sunny_router)
    app.include_router(agents_router)
    app.include_router(workspace_router)
    app.include_router(notifications_router)
    app.include_router(profile_router)
    app.include_router(focus_router)

    return app
