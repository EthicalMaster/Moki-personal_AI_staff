"""Sage — Deep-Learning & Knowledge specialist agent."""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from app.services.ai_provider import AIProviderError, AIProviderService
from app.storage.interfaces import UserProfileRecord

SageMode = Literal["explain", "quiz", "summarize", "gaps", "revision_plan", "code"]
SageDifficulty = Literal["beginner", "intermediate", "deep", "auto"]


class SageAgentError(RuntimeError):
    """Raised when Sage cannot complete a study request."""


def _extract_suggested_tasks(text: str) -> list[dict[str, Any]]:
    """Extract optional structured revision blocks when Sage returns a revision plan."""
    tasks: list[dict[str, Any]] = []
    for line in text.splitlines():
        cleaned = line.strip()
        if not cleaned.startswith(("-", "*", "•")):
            continue
        item = cleaned.lstrip("-*• ").strip()
        if len(item) < 6:
            continue
        dur_match = re.search(r"\((\d{2,3})\s*(?:min|m|minutes)\)", item, flags=re.IGNORECASE)
        duration = int(dur_match.group(1)) if dur_match else 45
        title = re.sub(r"\*\*|\(\d+\s*(?:min|m|minutes)\)", "", item).strip(" :-")
        if title and any(tok in item.lower() for tok in ("drill", "revise", "review", "practice", "quiz", "study", "module", "session", "day ")):
            tasks.append({"title": title[:140], "duration_minutes": max(15, min(duration, 180)), "priority": "P1"})
        if len(tasks) >= 5:
            break
    return tasks


class SageAgent:
    """Learning mentor supporting concept breakdown, uploaded study materials, quizzes, gaps, and revision."""

    def __init__(self, ai_provider: AIProviderService) -> None:
        self._ai = ai_provider

    async def answer(
        self,
        topic_or_prompt: str,
        *,
        profile: UserProfileRecord | None = None,
        mode: SageMode = "explain",
        difficulty: SageDifficulty = "auto",
        knowledge_docs: list[dict[str, Any]] | None = None,
        study_tasks: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        cleaned = topic_or_prompt.strip()
        if not cleaned:
            raise SageAgentError("Ask Sage what topic, code, or uploaded study notes you want to practice.")

        context_lines: list[str] = []
        if profile is not None:
            if profile.role_or_context:
                context_lines.append(f"Learner context: {profile.role_or_context}")
            if profile.agent_preferences.scout.research_interests:
                context_lines.append(
                    "Subjects/interests: " + ", ".join(profile.agent_preferences.scout.research_interests)
                )
            context_lines.append(f"Preferred tone: {profile.agent_preferences.echo.tone}")

        mode_instructions = {
            "explain": (
                "Structure clearly in Markdown with:\n"
                "1. **Core Intuition (Feynman Style)** tailored to the requested difficulty.\n"
                "2. **Key Mechanics / Step-by-Step Breakdown**.\n"
                "3. **Active Recall Check (3 Quick Questions)** with brief spoiler/hint answers.\n"
                "4. **Next 25-Minute Focus Drill**."
            ),
            "quiz": (
                "Create a targeted 5-question active-recall quiz (mix conceptual, applied, and trap-check questions) "
                "with clear answer explanations tucked cleanly under an `Answer Key` section at the bottom."
            ),
            "summarize": (
                "Synthesize the provided Knowledge Memory study notes cleanly into: Executive Summary, "
                "Core Definitions, High-Yield Formulas/Patterns, and Common Pitfalls."
            ),
            "gaps": (
                "Diagnose likely conceptual gaps, prerequisites to reinforce, and misconceptions from the prompt "
                "and any provided notes/tasks, then give a concrete remediation checklist."
            ),
            "revision_plan": (
                "Produce a realistic spaced-repetition revision plan grounded in the learner's pending deadlines. "
                "Format actionable study blocks as bullet points like `- **Block title** (45 min): focus objective` "
                "so Sunny & Pip can schedule them when requested."
            ),
            "code": (
                "Break down the programming concept or code snippet step by step: Mental Model, Execution/Complexity Trace, "
                "Edge Cases/Bugs to watch for, and a concise hands-on coding drill."
            ),
        }

        difficulty_note = (
            f"Target difficulty level: **{difficulty}** (adjust vocabulary, depth, and examples accordingly)."
            if difficulty != "auto"
            else "Match explanation depth cleanly to the user's question and background."
        )

        permitted_docs = [
            doc
            for doc in (knowledge_docs or [])
            if not isinstance(doc.get("agent_access"), list) or "sage" in doc["agent_access"]
        ][:5]
        referenced_docs = [
            {
                "id": d.get("id"),
                "title": d.get("title") or d.get("category") or "Study Note",
                "source_type": d.get("source_type", "uploaded_doc"),
            }
            for d in permitted_docs
        ]

        prompt_sections = [f"User request ({mode}):\n{cleaned}"]
        if permitted_docs:
            prompt_sections.append(
                "Permitted Knowledge Memory notes & study material:\n"
                + json.dumps(
                    [
                        {
                            "title": d.get("title") or d.get("category"),
                            "content": str(d.get("text") or "")[:1200],
                            "confidence": d.get("confidence", "confirmed"),
                        }
                        for d in permitted_docs
                    ],
                    ensure_ascii=False,
                )
            )
        if study_tasks:
            prompt_sections.append(
                "Pending study/workspace tasks (context only, do not pretend already rescheduled):\n"
                + json.dumps(
                    [
                        {
                            "title": t.get("title"),
                            "deadline": t.get("deadline"),
                            "priority": t.get("priority"),
                        }
                        for t in study_tasks[:8]
                    ],
                    ensure_ascii=False,
                )
            )

        system_prompt = (
            "You are Sage, MOKI's Study & Deep-Learning Specialist unlocked by dedicated focus. "
            "Help the user truly master concepts, avoid passive cramming, and rely only on grounded facts.\n"
            f"{difficulty_note}\n"
            f"{mode_instructions.get(mode, mode_instructions['explain'])}\n"
            + ("\n".join(context_lines) if context_lines else "")
        )

        try:
            result = await self._ai.generate_text(
                system_prompt=system_prompt,
                user_prompt="\n\n".join(prompt_sections),
                temperature=0.3,
            )
        except AIProviderError as exc:
            raise SageAgentError(str(exc)) from exc

        answer_text = result.text.strip()
        suggested_tasks = _extract_suggested_tasks(answer_text) if mode in ("revision_plan", "gaps") else []
        return {
            "agent": "sage",
            "mode": mode,
            "difficulty": difficulty,
            "answer": answer_text,
            "provider": result.provider,
            "sources": [],
            "referenced_docs": referenced_docs,
            "suggested_study_tasks": suggested_tasks,
        }
