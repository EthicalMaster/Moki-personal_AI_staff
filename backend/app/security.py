"""Authentication boundaries, Supabase JWT verification, and HTTP security middleware."""

from __future__ import annotations

import re
import time
from typing import Protocol
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, status
import httpx
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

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

        kwargs: dict[str, object] = {"timeout": 10.0}
        if self._transport is not None:
            kwargs["transport"] = self._transport

        try:
            async with httpx.AsyncClient(**kwargs) as client:  # type: ignore[arg-type]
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


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline defensive HTTP headers to all responses."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response
