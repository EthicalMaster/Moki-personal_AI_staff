"""Sage — Secret unlockable Study & Deep-Learning specialist agent."""

from __future__ import annotations

from typing import Any

from app.services.ai_provider import AIProviderError, AIProviderService
from app.storage.interfaces import UserProfileRecord


class SageAgentError(RuntimeError):
    """Raised when Sage cannot complete a study request."""


class SageAgent:
    """Deep-learning mentor offering Feynman breakdowns, recall quizzes, and study plans."""

    def __init__(self, ai_provider: AIProviderService) -> None:
        self._ai = ai_provider

    async def answer(
        self,
        topic_or_prompt: str,
        *,
        profile: UserProfileRecord | None = None,
    ) -> dict[str, Any]:
        cleaned = topic_or_prompt.strip()
        if not cleaned:
            raise SageAgentError("Ask Sage what topic, course, or concept you want to learn or practice.")

        context_lines: list[str] = []
        if profile is not None:
            if profile.role_or_context:
                context_lines.append(f"Learner context: {profile.role_or_context}")
            if profile.agent_preferences.scout.research_interests:
                context_lines.append(
                    "Subjects/interests: " + ", ".join(profile.agent_preferences.scout.research_interests)
                )
            context_lines.append(f"Preferred tone: {profile.agent_preferences.echo.tone}")

        system_prompt = (
            "You are Sage, MOKI's secret Study & Deep-Learning Specialist unlocked by dedicated focus. "
            "Help the user truly master the topic and avoid passive cramming.\n"
            "Structure responses cleanly in Markdown with:\n"
            "1. **Core Intuition (Feynman Style)** — clear mental model without jargon overload.\n"
            "2. **Key Mechanics / Breakdown** — concise bullet points.\n"
            "3. **Active Recall Check (3 Quick Questions)** — test understanding with brief hidden/collapsed or concise answer hints at the bottom.\n"
            "4. **Next 25-Minute Focus Drill** — concrete practice action.\n"
            + ("\n".join(context_lines) if context_lines else "")
        )

        try:
            result = await self._ai.generate_text(
                system_prompt=system_prompt,
                user_prompt=cleaned,
                temperature=0.35,
            )
        except AIProviderError as exc:
            raise SageAgentError(str(exc)) from exc

        return {
            "agent": "sage",
            "answer": result.text.strip(),
            "provider": result.provider,
            "sources": [],
        }
