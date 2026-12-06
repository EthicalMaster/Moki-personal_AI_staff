"""FastAPI dependency providers for settings, auth, storage, and runner."""

from fastapi import Request

from app.api.runner import RunRunner
from app.config import Settings
from app.security import Principal, TokenVerifier
from app.storage.interfaces import RunStore


def get_settings(request: Request) -> Settings:
    """Return application Settings stored on app.state."""
    return request.app.state.settings


def get_store(request: Request) -> RunStore:
    """Return configured RunStore stored on app.state."""
    return request.app.state.store


def get_runner(request: Request) -> RunRunner:
    """Return configured RunRunner stored on app.state."""
    return request.app.state.runner


def get_token_verifier(request: Request) -> TokenVerifier:
    """Return configured TokenVerifier stored on app.state."""
    return request.app.state.verifier


async def get_current_principal(request: Request) -> Principal:
    """Authenticate the incoming request using the configured TokenVerifier."""
    verifier = get_token_verifier(request)
    if hasattr(verifier, "verify_request_async"):
        return await verifier.verify_request_async(request)  # type: ignore[no-any-return]
    return verifier.verify_request(request)
