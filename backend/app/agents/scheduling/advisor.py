"""Optional AI clash analysis with a safe deterministic fallback."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from app.services.ai_provider import AIProviderService

RULES_PATH = Path(__file__).with_name("notes_rules.md")


def load_rules() -> str:
    return (
        RULES_PATH.read_text(encoding="utf-8")
        if RULES_PATH.exists()
        else "Protect P0 tasks. Prefer moving P2, then P1. Offer 2-3 options."
    )


def deterministic_fallback(
    proposed_task: dict[str, Any],
    clashes: list[dict[str, Any]],
    all_tasks: list[dict[str, Any]],
) -> dict[str, str]:
    names = ", ".join(
        f"{item.get('title', 'Untitled')} ({item.get('priority', 'P2')})"
        for item in clashes
    )
    protected = [item for item in clashes if item.get("priority") == "P0"]
    if protected:
        note = " A P0 task is involved and must not be moved without explicit user approval."
    else:
        note = " Prefer moving P2 tasks first, then P1 tasks; do not silently move any task."
    return {
        "ripple_analysis": (
            f"'{proposed_task.get('title', 'New task')}' overlaps with {names}. "
            f"Review nearby commitments and deadlines across {len(all_tasks)} task(s)."
            + note
        ),
        "tradeoff_options": (
            "Option 1: Keep the existing commitments and move the proposed task to a free slot.\n"
            "Option 2: If a conflicting P2 task exists, propose moving it to a free slot (ask before applying).\n"
            "Option 3: Ask whether the proposed task can be split into shorter sessions.\n"
            "No schedule changes have been applied. Which option would you like to consider?"
        ),
    }


def resolve_clash_flow(
    proposed_task: dict[str, Any],
    clashes: list[dict[str, Any]],
    all_tasks: list[dict[str, Any]],
    api_key: str | None = None,
    model: str = "gemini-3.5-flash-lite",
    ai_provider: AIProviderService | None = None,
) -> dict[str, str]:
    """Run the two analysis stages via shared AIProviderService; fall back safely on error."""
    provider = ai_provider
    if provider is None:
        key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not key:
            return deterministic_fallback(proposed_task, clashes, all_tasks)
        provider = AIProviderService(
            google_api_key=key,
            gemini_model=model,
            timeout_seconds=20.0,
        )

    if not provider.is_configured():
        return deterministic_fallback(proposed_task, clashes, all_tasks)

    try:
        rules = load_rules()
        payload = {
            "proposed_task": proposed_task,
            "clashes": clashes,
            "all_tasks": all_tasks,
        }
        first = provider.generate_text_sync(
            system_prompt=(
                "Analyze direct clashes, downstream ripple effects, and urgency. "
                "Do not invent available calendar slots. Return concise prose."
            ),
            user_prompt=json.dumps(payload),
            temperature=0.2,
        )
        ripple = first.text.strip()
        if not ripple:
            return deterministic_fallback(proposed_task, clashes, all_tasks)

        second = provider.generate_text_sync(
            system_prompt=(
                "Provide 2-3 scheduling trade-off options without inventing exact free slots. "
                "Never move P0 without explicit approval. State trade-offs and ask the user."
            ),
            user_prompt=(
                f"Rules:\n{rules}\n\nContext:\n{json.dumps(payload)}\n\n"
                f"Ripple analysis:\n{ripple}"
            ),
            temperature=0.2,
        )
        options = second.text.strip()
        if not options:
            return deterministic_fallback(proposed_task, clashes, all_tasks)
        return {"ripple_analysis": ripple, "tradeoff_options": options}
    except Exception:
        # Provider outages, bad credentials, and parsing errors must not crash scheduling.
        return deterministic_fallback(proposed_task, clashes, all_tasks)
