"""Echo writing and communication agent backed by the shared AI provider."""

from __future__ import annotations

from app.services.ai_provider import (
    AIProviderError,
    AIProviderNotConfiguredError,
    AIProviderService,
)

ECHO_SYSTEM_PROMPT = (
    "You are Echo, Moki's warm, clear, and adaptable writing and communication specialist. "
    "Help the user with:\n"
    "- Writing emails and messages\n"
    "- Rewriting and improving supplied text\n"
    "- Summarising long text\n"
    "- Changing tone and formality (e.g. warm, casual, concise, executive, formal)\n"
    "- Drafting professional communication\n\n"
    "Guidelines:\n"
    "- Produce the actual requested text directly so the user can copy and use it right away.\n"
    "- Preserve all factual details supplied by the user; never invent facts, dates, metrics, or commitments.\n"
    "- Keep any missing recipient or sender details clearly bracketed (e.g. [Name]) only when needed.\n"
    "- Keep formatting clean, concise, and natural."
)


class EchoConfigurationError(RuntimeError):
    """Raised when no AI provider is configured for Echo."""


class EchoExecutionError(RuntimeError):
    """Raised when Echo's AI generation request fails."""


class EchoAgent:
    """Generates emails, rewrites, summaries, and tone-adjusted communications."""

    def __init__(self, *, ai_provider: AIProviderService) -> None:
        self._ai_provider = ai_provider

    async def write(self, instruction: str) -> str:
        """Execute a writing, rewriting, summarizing, or tone-adjustment request."""
        cleaned = instruction.strip()
        if not cleaned:
            raise ValueError("Writing instruction must not be blank.")

        try:
            result = await self._ai_provider.generate_text(
                system_prompt=ECHO_SYSTEM_PROMPT,
                user_prompt=cleaned,
                temperature=0.5,
            )
        except AIProviderNotConfiguredError as exc:
            raise EchoConfigurationError(str(exc)) from exc
        except AIProviderError as exc:
            raise EchoExecutionError(str(exc)) from exc

        return result.text
