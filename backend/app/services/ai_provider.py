"""Shared backend AI provider service with Groq primary and Gemini fallback."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, Literal

import httpx

logger = logging.getLogger(__name__)

ProviderName = Literal["groq", "gemini"]

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"


class AIProviderError(RuntimeError):
    """Raised when AI text generation fails across configured providers."""


class AIProviderNotConfiguredError(AIProviderError):
    """Raised when neither Groq nor Gemini API credentials are configured."""


@dataclass(frozen=True, slots=True)
class AIProviderResult:
    """Generated text response with the provider and model that served it."""

    text: str
    provider: ProviderName
    model: str


def _clean_secret(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _sanitize_error_detail(detail: str, secrets: list[str]) -> str:
    sanitized = detail
    for secret in secrets:
        if secret:
            sanitized = sanitized.replace(secret, "[REDACTED]")
    return sanitized


class AIProviderService:
    """Calls Groq first and falls back to Gemini over httpx without exposing keys."""

    def __init__(
        self,
        *,
        groq_api_key: str | None = None,
        google_api_key: str | None = None,
        groq_model: str = "openai/gpt-oss-120b",
        gemini_model: str = "gemini-3.5-flash-lite",
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
        sync_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._groq_api_key = _clean_secret(groq_api_key)
        self._google_api_key = _clean_secret(google_api_key)
        self._groq_model = groq_model.strip() or "openai/gpt-oss-120b"
        self._gemini_model = gemini_model.strip() or "gemini-3.5-flash-lite"
        self._timeout_seconds = timeout_seconds
        self._transport = transport
        self._sync_transport = sync_transport

    def is_configured(self) -> bool:
        """Return True if at least one AI provider key is configured."""
        return bool(self._groq_api_key or self._google_api_key)

    def configured_providers(self) -> list[ProviderName]:
        """Return configured providers in priority order."""
        order: list[ProviderName] = []
        if self._groq_api_key:
            order.append("groq")
        if self._google_api_key:
            order.append("gemini")
        return order

    def _build_client(self) -> httpx.AsyncClient:
        kwargs: dict[str, Any] = {"timeout": self._timeout_seconds}
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.AsyncClient(**kwargs)

    def _build_sync_client(self) -> httpx.Client:
        kwargs: dict[str, Any] = {"timeout": self._timeout_seconds}
        if self._sync_transport is not None:
            kwargs["transport"] = self._sync_transport
        return httpx.Client(**kwargs)

    def _build_groq_request(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int | None,
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        assert self._groq_api_key is not None
        payload: dict[str, Any] = {
            "model": self._groq_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        headers = {
            "Authorization": f"Bearer {self._groq_api_key}",
            "Content-Type": "application/json",
        }
        return GROQ_CHAT_COMPLETIONS_URL, headers, payload

    @staticmethod
    def _parse_groq_response(response: httpx.Response) -> str:
        if response.status_code >= 400:
            raise AIProviderError(f"Groq HTTP {response.status_code}")

        data = response.json()
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise AIProviderError("Groq response contained no choices.")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise AIProviderError("Groq response contained empty content.")
        return content.strip()

    def _build_gemini_request(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int | None,
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        assert self._google_api_key is not None
        url = f"{GEMINI_API_BASE_URL}/{self._gemini_model}:generateContent"
        generation_config: dict[str, Any] = {"temperature": temperature}
        if max_tokens is not None:
            generation_config["maxOutputTokens"] = max_tokens

        payload: dict[str, Any] = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": generation_config,
        }
        headers = {
            "x-goog-api-key": self._google_api_key,
            "Content-Type": "application/json",
        }
        return url, headers, payload

    @staticmethod
    def _parse_gemini_response(response: httpx.Response) -> str:
        if response.status_code >= 400:
            raise AIProviderError(f"Gemini HTTP {response.status_code}")

        data = response.json()
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise AIProviderError("Gemini response contained no candidates.")
        content = candidates[0].get("content") if isinstance(candidates[0], dict) else None
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list) or not parts:
            raise AIProviderError("Gemini response contained no parts.")
        text = "".join(
            part.get("text", "")
            for part in parts
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ).strip()
        if not text:
            raise AIProviderError("Gemini response contained empty text.")
        return text

    async def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        max_tokens: int | None = None,
    ) -> AIProviderResult:
        """Generate text asynchronously using Groq first, falling back to Gemini."""
        providers = self.configured_providers()
        if not providers:
            raise AIProviderNotConfiguredError(
                "No AI provider is configured. Set GROQ_API_KEY or GOOGLE_API_KEY on the backend."
            )

        secrets = [s for s in (self._groq_api_key, self._google_api_key) if s]
        errors: list[str] = []

        for provider in providers:
            try:
                if provider == "groq":
                    url, headers, payload = self._build_groq_request(
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                    async with self._build_client() as client:
                        response = await client.post(url, headers=headers, json=payload)
                    text = self._parse_groq_response(response)
                    return AIProviderResult(
                        text=text,
                        provider="groq",
                        model=self._groq_model,
                    )

                url, headers, payload = self._build_gemini_request(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                async with self._build_client() as client:
                    response = await client.post(url, headers=headers, json=payload)
                text = self._parse_gemini_response(response)
                return AIProviderResult(
                    text=text,
                    provider="gemini",
                    model=self._gemini_model,
                )
            except Exception as exc:
                safe_reason = _sanitize_error_detail(
                    f"{type(exc).__name__}: {exc}",
                    secrets,
                )
                logger.warning(
                    "AI provider '%s' failed (%s); %s",
                    provider,
                    safe_reason,
                    "trying fallback provider" if provider != providers[-1] else "no fallback remaining",
                )
                errors.append(f"{provider}: {type(exc).__name__}")

        raise AIProviderError(
            f"AI generation failed across configured providers ({', '.join(errors)})."
        )

    def generate_text_sync(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.4,
        max_tokens: int | None = None,
    ) -> AIProviderResult:
        """Synchronous sibling of ``generate_text`` for threaded scheduling helpers."""
        providers = self.configured_providers()
        if not providers:
            raise AIProviderNotConfiguredError(
                "No AI provider is configured. Set GROQ_API_KEY or GOOGLE_API_KEY on the backend."
            )

        secrets = [s for s in (self._groq_api_key, self._google_api_key) if s]
        errors: list[str] = []

        for provider in providers:
            try:
                if provider == "groq":
                    url, headers, payload = self._build_groq_request(
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                    with self._build_sync_client() as client:
                        response = client.post(url, headers=headers, json=payload)
                    text = self._parse_groq_response(response)
                    return AIProviderResult(
                        text=text,
                        provider="groq",
                        model=self._groq_model,
                    )

                url, headers, payload = self._build_gemini_request(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                with self._build_sync_client() as client:
                    response = client.post(url, headers=headers, json=payload)
                text = self._parse_gemini_response(response)
                return AIProviderResult(
                    text=text,
                    provider="gemini",
                    model=self._gemini_model,
                )
            except Exception as exc:
                safe_reason = _sanitize_error_detail(
                    f"{type(exc).__name__}: {exc}",
                    secrets,
                )
                logger.warning(
                    "AI provider '%s' failed (%s); %s",
                    provider,
                    safe_reason,
                    "trying fallback provider" if provider != providers[-1] else "no fallback remaining",
                )
                errors.append(f"{provider}: {type(exc).__name__}")

        raise AIProviderError(
            f"AI generation failed across configured providers ({', '.join(errors)})."
        )
