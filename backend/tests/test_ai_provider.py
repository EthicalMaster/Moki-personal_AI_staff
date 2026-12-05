"""Tests for the shared AIProviderService (Groq primary, Gemini fallback)."""

import asyncio
import json
import logging

import httpx
import pytest

from app.services.ai_provider import (
    AIProviderError,
    AIProviderNotConfiguredError,
    AIProviderService,
)


def test_groq_selected_first_when_both_configured() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if "api.groq.com" in str(request.url):
            assert request.headers["authorization"] == "Bearer groq-secret-123"
            body = json.loads(request.content.decode())
            assert body["model"] == "llama-custom-test"
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "Hello from Groq"}}]},
            )
        raise AssertionError("Gemini should not be called when Groq succeeds")

    service = AIProviderService(
        groq_api_key="groq-secret-123",
        google_api_key="google-secret-456",
        groq_model="llama-custom-test",
        transport=httpx.MockTransport(handler),
    )

    result = asyncio.run(
        service.generate_text(system_prompt="Be concise.", user_prompt="Say hi")
    )
    assert result.provider == "groq"
    assert result.model == "llama-custom-test"
    assert result.text == "Hello from Groq"
    assert len(calls) == 1
    assert "api.groq.com" in calls[0]


def test_gemini_fallback_when_groq_fails() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if "api.groq.com" in url:
            return httpx.Response(503, json={"error": {"message": "Groq overloaded"}})
        if "generativelanguage.googleapis.com" in url:
            assert request.headers["x-goog-api-key"] == "google-secret-456"
            assert "gemini-3.5-flash-lite" in url
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {"content": {"parts": [{"text": "Fallback from Gemini"}]}}
                    ]
                },
            )
        raise AssertionError(f"Unexpected URL: {url}")

    service = AIProviderService(
        groq_api_key="groq-secret-123",
        google_api_key="google-secret-456",
        gemini_model="gemini-3.5-flash-lite",
        transport=httpx.MockTransport(handler),
    )

    result = asyncio.run(
        service.generate_text(system_prompt="Be concise.", user_prompt="Draft reply")
    )
    assert result.provider == "gemini"
    assert result.model == "gemini-3.5-flash-lite"
    assert result.text == "Fallback from Gemini"
    assert len(calls) == 2


def test_both_providers_unavailable_raises_clear_error() -> None:
    service = AIProviderService(groq_api_key=None, google_api_key="   ")

    with pytest.raises(AIProviderNotConfiguredError) as exc_info:
        asyncio.run(
            service.generate_text(system_prompt="System", user_prompt="Hello")
        )

    assert "GROQ_API_KEY" in str(exc_info.value)
    assert "GOOGLE_API_KEY" in str(exc_info.value)


def test_provider_errors_never_leak_api_keys(caplog: pytest.LogCaptureFixture) -> None:
    groq_secret = "gsk_super_secret_value_999"
    google_secret = "AIza_super_secret_value_888"

    def handler(request: httpx.Request) -> httpx.Response:
        if "api.groq.com" in str(request.url):
            raise httpx.ConnectTimeout(f"Failed with {groq_secret}")
        return httpx.Response(500, json={"error": f"Failed with {google_secret}"})

    service = AIProviderService(
        groq_api_key=groq_secret,
        google_api_key=google_secret,
        transport=httpx.MockTransport(handler),
    )

    with caplog.at_level(logging.WARNING):
        with pytest.raises(AIProviderError) as exc_info:
            asyncio.run(
                service.generate_text(system_prompt="System", user_prompt="Hello")
            )

    assert groq_secret not in str(exc_info.value)
    assert google_secret not in str(exc_info.value)
    assert groq_secret not in caplog.text
    assert google_secret not in caplog.text
