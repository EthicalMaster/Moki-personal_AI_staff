"""Shared pytest fixtures for the MOKI backend test suite."""

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Explicit test-environment settings with fast SSE keepalives."""
    return Settings(
        _env_file=None,
        app_env="test",
        storage_backend="memory",
        allow_local_dev_auth=True,
        sse_keepalive_seconds=0.05,
        max_event_buffer_size=32,
        max_message_length=200,
        synthetic_step_delay_seconds=0.0,
        rate_limit_enabled=False,
    )


@pytest.fixture
def client(test_settings: Settings):
    """Yield a FastAPI TestClient running lifespan hooks."""
    app = create_app(settings=test_settings)
    with TestClient(app) as test_client:
        yield test_client


def auth_headers(user_id: str = "user-a") -> dict[str, str]:
    """Return local/test bearer auth headers for a caller."""
    return {"Authorization": f"Bearer dev:{user_id}"}
