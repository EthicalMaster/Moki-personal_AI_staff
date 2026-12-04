"""Authentication boundaries and HTTP security middleware."""

import re
from typing import Protocol

from fastapi import HTTPException, Request, status
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.config import Settings

_DEV_USER_PATTERN = re.compile(r"^[A-Za-z0-9._:@-]{1,128}$")
_DEV_USER_HEADER = "x-moki-dev-user"


class Principal(BaseModel, frozen=True):
    """Authenticated caller identity used for ownership checks."""

    user_id: str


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


class LocalDevTokenVerifier:
    """Explicit local/test-only verifier accepting dev bearer tokens or dev header.

    Never reads credentials from URL query parameters and refuses to run outside
    explicit ``local`` or ``test`` environments.
    """

    def __init__(self, settings: Settings) -> None:
        if settings.app_env not in ("local", "test") or not settings.allow_local_dev_auth:
            raise RuntimeError(
                "LocalDevTokenVerifier can only be instantiated in local/test with allow_local_dev_auth=True."
            )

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
    if settings.app_env in ("local", "test") and settings.allow_local_dev_auth:
        return LocalDevTokenVerifier(settings)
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
