"""Authentication boundaries, Supabase JWT verification, and HTTP security middleware."""

from __future__ import annotations

from collections import deque
import hashlib
import re
import time
from typing import Protocol
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, status
import httpx
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse, Response
from uuid import uuid4

from app.config import Settings

_DEV_USER_PATTERN = re.compile(r"^[A-Za-z0-9._:@-]{1,128}$")
_DEV_USER_HEADER = "x-moki-dev-user"


class Principal(BaseModel, frozen=True):
    """Authenticated caller identity used for ownership checks."""

    user_id: str
    email: str | None = None
    display_name: str | None = None
    provider: str | None = None


class TokenVerifier(Protocol):
    """Contract for verifying caller credentials."""

    def verify_request(self, request: Request) -> Principal:
        """Return an authenticated Principal or raise HTTPException."""


def _validate_user_id(raw_user_id: str) -> str:
    user_id = raw_user_id.strip()
    if not _DEV_USER_PATTERN.fullmatch(user_id):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid caller identity format.",
        )
    return user_id


class SupabaseTokenVerifier:
    """Verifies Supabase Auth access tokens against Supabase GoTrue /auth/v1/user."""

    def __init__(
        self,
        *,
        supabase_url: str,
        supabase_secret_key: str,
        transport: httpx.AsyncBaseTransport | None = None,
        cache_ttl_seconds: float = 60.0,
    ) -> None:
        parsed = urlsplit(supabase_url.strip().rstrip("/"))
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("SUPABASE_URL must be a valid http(s) URL.")
        self._auth_user_url = f"{parsed.scheme}://{parsed.netloc}/auth/v1/user"
        self._api_key = supabase_secret_key.strip()
        if not self._api_key:
            raise ValueError("SUPABASE_SECRET_KEY must not be blank.")
        self._transport = transport
        self._cache_ttl = max(0.0, cache_ttl_seconds)
        self._cache: dict[str, tuple[Principal, float]] = {}
        self._max_cache_entries = 2048
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            kwargs: dict[str, object] = {
                "timeout": 10.0,
                "limits": httpx.Limits(max_connections=100, max_keepalive_connections=20),
            }
            if self._transport is not None:
                kwargs["transport"] = self._transport
            self._client = httpx.AsyncClient(**kwargs)  # type: ignore[arg-type]
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def verify_request(self, request: Request) -> Principal:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Async verification required for SupabaseTokenVerifier.",
        )

    async def verify_request_async(self, request: Request) -> Principal:
        auth_header = request.headers.get("authorization", "").strip()
        if not auth_header:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            )
        scheme, _, token = auth_header.partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not token or token.startswith("dev:"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid bearer token.",
            )

        now = time.monotonic()
        cached = self._cache.get(token)
        if cached is not None:
            cached_principal, expires_at = cached
            if now < expires_at:
                return cached_principal
            self._cache.pop(token, None)

        try:
            client = self._get_client()
            resp = await client.get(
                self._auth_user_url,
                headers={
                    "apikey": self._api_key,
                    "Authorization": f"Bearer {token}",
                },
            )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication verification service unavailable.",
            ) from exc

        if resp.status_code in (401, 403):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired session token.",
            )
        if resp.status_code >= 500:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication verification service error.",
            )
        if not resp.is_success:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unable to verify session token.",
            )

        data = resp.json()
        raw_id = data.get("id") if isinstance(data, dict) else None
        if not isinstance(raw_id, str) or not raw_id.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authenticated user identity missing.",
            )
        user_id = _validate_user_id(raw_id)

        email: str | None = None
        display_name: str | None = None
        provider: str | None = None
        if isinstance(data, dict):
            raw_email = data.get("email")
            if isinstance(raw_email, str) and raw_email.strip():
                email = raw_email.strip()
            meta = data.get("user_metadata")
            if isinstance(meta, dict):
                for key in ("full_name", "name"):
                    val = meta.get(key)
                    if isinstance(val, str) and val.strip():
                        display_name = val.strip()[:120]
                        break
            app_meta = data.get("app_metadata")
            if isinstance(app_meta, dict):
                raw_provider = app_meta.get("provider")
                if isinstance(raw_provider, str) and raw_provider.strip():
                    provider = raw_provider.strip()

        principal = Principal(
            user_id=user_id,
            email=email,
            display_name=display_name,
            provider=provider,
        )
        if self._cache_ttl > 0:
            if len(self._cache) >= self._max_cache_entries:
                expired = [k for k, (_, exp) in self._cache.items() if now >= exp]
                for k in expired:
                    self._cache.pop(k, None)
                if len(self._cache) >= self._max_cache_entries:
                    oldest_key = next(iter(self._cache))
                    self._cache.pop(oldest_key, None)
            self._cache[token] = (principal, now + self._cache_ttl)
        return principal


class LocalDevTokenVerifier:
    """Explicit local/test-only verifier accepting dev bearer tokens or dev header.

    Never reads credentials from URL query parameters and refuses to run outside
    explicit ``local`` or ``test`` environments. When Supabase Auth is also
    configured in local dev mode, real Supabase JWTs are verified too.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        supabase_verifier: SupabaseTokenVerifier | None = None,
    ) -> None:
        if settings.app_env not in ("local", "test") or not settings.allow_local_dev_auth:
            raise RuntimeError(
                "LocalDevTokenVerifier can only be instantiated in local/test with allow_local_dev_auth=True."
            )
        self._supabase_verifier = supabase_verifier

    def verify_request(self, request: Request) -> Principal:
        auth_header = request.headers.get("authorization", "").strip()
        if auth_header:
            scheme, _, token = auth_header.partition(" ")
            if scheme.lower() != "bearer" or not token.startswith("dev:"):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid development bearer token; expected 'Bearer dev:<user_id>'.",
                )
            return Principal(user_id=_validate_user_id(token.removeprefix("dev:")))

        dev_header = request.headers.get(_DEV_USER_HEADER, "").strip()
        if dev_header:
            return Principal(user_id=_validate_user_id(dev_header))

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide 'Authorization: Bearer dev:<user_id>' or 'X-Moki-Dev-User'.",
        )

    async def verify_request_async(self, request: Request) -> Principal:
        auth_header = request.headers.get("authorization", "").strip()
        if auth_header and self._supabase_verifier is not None:
            scheme, _, token = auth_header.partition(" ")
            if scheme.lower() == "bearer" and token and not token.startswith("dev:"):
                return await self._supabase_verifier.verify_request_async(request)
        return self.verify_request(request)

    async def aclose(self) -> None:
        if self._supabase_verifier is not None:
            await self._supabase_verifier.aclose()


class FailClosedTokenVerifier:
    """Fail-closed verifier used when production authentication is not yet configured."""

    def verify_request(self, request: Request) -> Principal:
        auth_header = request.headers.get("authorization", "").strip()
        if not auth_header:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication provider is not configured for this environment.",
        )


def build_token_verifier(settings: Settings) -> TokenVerifier:
    """Create the appropriate TokenVerifier for the current runtime settings."""
    supabase_verifier: SupabaseTokenVerifier | None = None
    if settings.supabase_url and settings.supabase_secret_key is not None:
        supabase_verifier = SupabaseTokenVerifier(
            supabase_url=settings.supabase_url,
            supabase_secret_key=settings.supabase_secret_key.get_secret_value(),
        )

    if settings.app_env in ("local", "test") and settings.allow_local_dev_auth:
        return LocalDevTokenVerifier(settings, supabase_verifier=supabase_verifier)
    if supabase_verifier is not None:
        return supabase_verifier
    return FailClosedTokenVerifier()


class RequestCorrelationMiddleware(BaseHTTPMiddleware):
    """Attach a deterministic X-Request-ID header for structured diagnostics."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        req_id = request.headers.get("x-request-id", "").strip() or f"req-{uuid4().hex[:12]}"
        request.state.request_id = req_id
        response = await call_next(request)
        response.headers.setdefault("X-Request-ID", req_id)
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline defensive HTTP headers to all responses."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        response.headers.setdefault("Cross-Origin-Resource-Policy", "cross-origin")
        return response


class MaxRequestBodyMiddleware:
    """Pure ASGI middleware rejecting oversized request payloads with HTTP 413."""

    def __init__(self, app, *, max_body_bytes: int = 65536) -> None:
        self.app = app
        self._max_bytes = max(1024, max_body_bytes)

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        raw_cl = headers.get(b"content-length")
        if raw_cl is not None:
            try:
                if int(raw_cl.decode("ascii")) > self._max_bytes:
                    resp = JSONResponse(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        content={
                            "error": {
                                "code": "payload_too_large",
                                "message": f"Request payload exceeds {self._max_bytes} bytes.",
                            }
                        },
                    )
                    await resp(scope, receive, send)
                    return
            except ValueError:
                pass

        seen = 0

        async def guarded_receive():
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self._max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"Request payload exceeds {self._max_bytes} bytes.",
                    )
            return message

        await self.app(scope, guarded_receive, send)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-caller sliding-window rate limiter with stricter bucket for AI/expensive mutations."""

    _AI_ROUTES = (
        ("POST", "/runs"),
        ("POST", "/agents/execute"),
        ("POST", "/sunny/weekly-plan"),
        ("POST", "/sunny/gmail/sync"),
        ("POST", "/sunny/org-email/propose"),
        ("POST", "/memories/knowledge/upload"),
        ("POST", "/referrals/apply"),
    )

    def __init__(
        self,
        app,
        *,
        requests_per_minute: int = 120,
        ai_requests_per_minute: int = 30,
        window_seconds: float = 60.0,
    ) -> None:
        super().__init__(app)
        self._general_limit = max(1, requests_per_minute)
        self._ai_limit = max(1, ai_requests_per_minute)
        self._window = max(1.0, window_seconds)
        self._buckets: dict[str, deque[float]] = {}
        self._max_buckets = 4096

    @staticmethod
    def _caller_key(request: Request) -> str:
        auth_header = request.headers.get("authorization", "").strip()
        if auth_header:
            digest = hashlib.sha256(auth_header.encode("utf-8")).hexdigest()[:16]
            return f"auth:{digest}"
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        client_host = forwarded or (request.client.host if request.client else "unknown")
        return f"ip:{client_host}"

    def _is_ai_route(self, method: str, path: str) -> bool:
        return any(m == method and path.startswith(p) for m, p in self._AI_ROUTES)

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.method == "OPTIONS" or request.url.path == "/health":
            return await call_next(request)

        now = time.monotonic()
        is_ai = self._is_ai_route(request.method, request.url.path)
        limit = self._ai_limit if is_ai else self._general_limit
        bucket_key = f"{'ai' if is_ai else 'gen'}:{self._caller_key(request)}"

        if len(self._buckets) >= self._max_buckets and bucket_key not in self._buckets:
            cutoff = now - self._window
            stale = [k for k, q in self._buckets.items() if not q or q[-1] < cutoff]
            for k in stale:
                self._buckets.pop(k, None)
            if len(self._buckets) >= self._max_buckets:
                self._buckets.clear()

        timestamps = self._buckets.setdefault(bucket_key, deque())
        cutoff = now - self._window
        while timestamps and timestamps[0] < cutoff:
            timestamps.popleft()

        if len(timestamps) >= limit:
            retry_after = max(1, int(self._window - (now - timestamps[0])) + 1)
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(retry_after)},
                content={
                    "error": {
                        "code": "rate_limited",
                        "message": "Too many requests. Please slow down and try again shortly.",
                    }
                },
            )

        timestamps.append(now)
        response = await call_next(request)
        response.headers.setdefault("X-RateLimit-Limit", str(limit))
        response.headers.setdefault("X-RateLimit-Remaining", str(max(0, limit - len(timestamps))))
        response.headers.setdefault("X-RateLimit-Scope", "process-local")
        return response
