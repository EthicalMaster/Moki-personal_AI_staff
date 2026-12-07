"""Shared Moki Context Engine: selective permission-aware retrieval & reference resolution."""

from __future__ import annotations

from datetime import UTC, datetime
import re
from typing import Any

_STOP_WORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "to",
        "my",
        "for",
        "on",
        "in",
        "at",
        "of",
        "with",
        "and",
        "or",
        "is",
        "it",
        "this",
        "that",
        "please",
        "can",
        "you",
        "move",
        "shift",
        "change",
        "update",
        "reschedule",
        "cancel",
        "delete",
        "mark",
        "done",
        "finish",
    }
)

_PRONOUN_HINTS = ("it", "that one", "this task", "the previous", "earlier", "same time", "instead")


def _tokenize(text: str) -> set[str]:
    return {
        tok
        for tok in re.findall(r"[a-z0-9]+", text.lower())
        if len(tok) > 1 and tok not in _STOP_WORDS
    }


def _bigrams(word: str) -> set[str]:
    if len(word) < 2:
        return {word}
    return {word[i : i + 2] for i in range(len(word) - 1)}


def _fuzzy_token_similarity(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.85
    ba, bb = _bigrams(a), _bigrams(b)
    if not ba or not bb:
        return 0.0
    return (2.0 * len(ba & bb)) / (len(ba) + len(bb))


def resolve_task_references(
    *,
    raw_message: str,
    pending_tasks: list[dict[str, Any]],
    recent_conversation: list[dict[str, Any]],
) -> dict[str, Any]:
    """Resolve explicit titles, minor typos, pronouns ('it'/'that one'), and recent turn context."""
    lowered = raw_message.lower()
    uses_pronoun = any(hint in lowered for hint in _PRONOUN_HINTS)
    msg_tokens = _tokenize(raw_message)

    scored: list[tuple[float, dict[str, Any], str]] = []
    recent_text = " ".join(
        f"{turn.get('user_message', '')} {turn.get('outcome', '')}"
        for turn in recent_conversation[-3:]
    ).lower()

    for task in pending_tasks:
        title = str(task.get("title") or "").strip()
        if not title:
            continue
        title_lower = title.lower()
        t_tokens = _tokenize(title)
        score = 0.0
        reason = "token_match"

        if title_lower in lowered:
            score += 3.0
            reason = "exact_phrase"
        elif msg_tokens and t_tokens:
            best_sim = 0.0
            hits = 0
            for mt in msg_tokens:
                tok_best = max(_fuzzy_token_similarity(mt, tt) for tt in t_tokens)
                best_sim = max(best_sim, tok_best)
                if tok_best >= 0.72:
                    hits += 1
            if hits:
                score += (hits / max(1, len(t_tokens))) * 2.0 + best_sim * 0.5
                reason = "fuzzy_match"

        if uses_pronoun and title_lower in recent_text:
            score += 1.6
            reason = "recent_conversation_pronoun"

        if score > 0.4:
            scored.append((score, task, reason))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    if not scored:
        confidence = "low" if uses_pronoun else "medium"
        return {
            "resolved_tasks": [],
            "confidence": confidence,
            "uses_pronoun_or_followup": uses_pronoun,
            "ambiguous": False,
        }

    top_score = scored[0][0]
    ambiguous = len(scored) > 1 and (top_score - scored[1][0]) < 0.25 and not uses_pronoun
    return {
        "resolved_tasks": [
            {
                "id": item[1].get("id"),
                "title": item[1].get("title"),
                "score": round(item[0], 2),
                "reason": item[2],
                "start": item[1].get("start"),
                "end": item[1].get("end"),
                "deadline": item[1].get("deadline"),
            }
            for item in scored[:3]
        ],
        "confidence": "medium" if ambiguous else "high",
        "uses_pronoun_or_followup": uses_pronoun,
        "ambiguous": ambiguous,
    }


class MokiContextEngine:
    """Selective, permission-aware cross-agent context builder with provenance tracking."""

    @staticmethod
    def select_memories_for_agent(
        *,
        agent: str,
        memories: list[dict[str, Any]],
        user_message: str,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        """Filter memories by agent permission allowlist and relevance without over-dumping."""
        msg_tokens = _tokenize(user_message)
        permitted: list[tuple[float, dict[str, Any]]] = []
        for mem in memories:
            allowed_agents = mem.get("agent_access")
            if isinstance(allowed_agents, list) and allowed_agents and agent not in allowed_agents:
                continue
            text_blob = f"{mem.get('title', '')} {mem.get('text', '')} {mem.get('category', '')}"
            m_tokens = _tokenize(text_blob)
            overlap = len(msg_tokens & m_tokens) if msg_tokens and m_tokens else 0
            confidence_bonus = 0.5 if mem.get("confidence", "confirmed") == "confirmed" else 0.1
            category_bonus = 0.0
            mem_cat = str(mem.get("memory_category") or mem.get("category") or "").lower()
            if agent == "sage" and mem_cat in ("knowledge", "goals"):
                category_bonus = 1.0
            elif agent in ("pip", "sunny") and mem_cat in ("experience", "routines", "profile", "goals"):
                category_bonus = 0.6
            elif agent in ("scout", "echo") and mem_cat in ("knowledge", "profile", "preferences"):
                category_bonus = 0.6
            score = overlap * 1.5 + confidence_bonus + category_bonus
            permitted.append(
                (
                    score,
                    {
                        "id": mem.get("id"),
                        "category": mem.get("memory_category") or mem.get("category"),
                        "title": mem.get("title"),
                        "text": str(mem.get("text") or "")[:360],
                        "confidence": mem.get("confidence", "confirmed"),
                        "source_type": mem.get("source_type", "user_explicit"),
                        "created_at": mem.get("created_at"),
                    },
                )
            )
        permitted.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in permitted[:limit]]

    @classmethod
    def build_specialist_context(
        cls,
        *,
        agent: str,
        raw_user_message: str,
        workspace_snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        """Return only the scoped slice of context each specialist legitimately needs."""
        memories = workspace_snapshot.get("memories") or []
        scoped_memories = cls.select_memories_for_agent(
            agent=agent,
            memories=memories,
            user_message=raw_user_message,
        )
        base: dict[str, Any] = {
            "original_user_message": raw_user_message,
            "current_datetime": workspace_snapshot.get("current_datetime"),
            "agent_preferences": (workspace_snapshot.get("agent_preferences") or {}).get(agent, {}),
            "workspace_memories": scoped_memories,
            "reference_resolution": workspace_snapshot.get("reference_resolution", {}),
        }
        if agent in ("pip", "sunny"):
            base["pending_tasks"] = workspace_snapshot.get("pending_tasks", [])
            base["recent_conversation"] = workspace_snapshot.get("recent_conversation", [])
            base["work_email_status"] = workspace_snapshot.get("work_email_status", {})
        elif agent == "echo":
            base["user_profile"] = {
                "display_name": (workspace_snapshot.get("user_profile") or {}).get("display_name"),
                "role_or_context": (workspace_snapshot.get("user_profile") or {}).get("role_or_context"),
            }
            base["recent_conversation"] = (workspace_snapshot.get("recent_conversation") or [])[-3:]
        elif agent == "scout":
            base["user_profile"] = {
                "primary_focus": (workspace_snapshot.get("user_profile") or {}).get("primary_focus"),
            }
        return base

    @staticmethod
    def build_provenance_summary(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
        """Build structured provenance entries for SSE context_retrieved events."""
        now_iso = datetime.now(UTC).isoformat()
        sources = [
            {
                "source": "workspace_tasks",
                "count": int(snapshot.get("pending_tasks_count") or 0),
                "timestamp": now_iso,
                "permitted": True,
            },
            {
                "source": "memory_centre",
                "count": len(snapshot.get("memories") or []),
                "timestamp": now_iso,
                "permitted": True,
            },
            {
                "source": "conversation_history",
                "count": len(snapshot.get("recent_conversation") or []),
                "timestamp": now_iso,
                "permitted": True,
            },
        ]
        email_status = snapshot.get("work_email_status") or {}
        if email_status.get("work_email"):
            sources.append(
                {
                    "source": "institutional_mail",
                    "detail": email_status.get("work_email"),
                    "gmail_oauth_connected": bool(email_status.get("gmail_oauth_connected")),
                    "timestamp": email_status.get("last_synced_at") or now_iso,
                    "permitted": True,
                }
            )
        return sources
