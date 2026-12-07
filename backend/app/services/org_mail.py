"""Strict student & organizational email guard + Sunny schedule extraction."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import json
import logging
import re
from typing import Any, Literal

from app.services.ai_provider import AIProviderService

logger = logging.getLogger(__name__)

OrgEmailKind = Literal["student", "organizational"]

PERSONAL_EMAIL_DOMAINS: frozenset[str] = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "yahoo.com",
        "yahoo.co.in",
        "yahoo.co.uk",
        "ymail.com",
        "rocketmail.com",
        "outlook.com",
        "hotmail.com",
        "live.com",
        "msn.com",
        "icloud.com",
        "me.com",
        "mac.com",
        "proton.me",
        "protonmail.com",
        "pm.me",
        "aol.com",
        "zoho.com",
        "gmx.com",
        "mail.com",
        "yandex.com",
        "yandex.ru",
        "rediffmail.com",
    }
)

_PERSONAL_SUBJECT_KEYWORDS: tuple[str, ...] = (
    "your order",
    "order shipped",
    "delivery update",
    "bank statement",
    "credit card",
    "debit card",
    "one-time password",
    "verification code",
    "otp",
    "swiggy",
    "zomato",
    "amazon",
    "flipkart",
    "netflix",
    "spotify",
    "promotions",
    "unsubscribe from this newsletter",
)

_EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)$")


def extract_email_domain(raw_email: str) -> str:
    cleaned = raw_email.strip().lower()
    match = _EMAIL_RE.fullmatch(cleaned)
    if not match:
        raise ValueError("Please enter a valid email address.")
    return match.group(1)


def is_personal_email_domain(domain: str) -> bool:
    normalized = domain.strip().lower().lstrip("@")
    if normalized in PERSONAL_EMAIL_DOMAINS:
        return True
    parts = normalized.split(".")
    if len(parts) >= 2 and ".".join(parts[-2:]) in PERSONAL_EMAIL_DOMAINS:
        return True
    return False


def classify_org_email_domain(domain: str) -> OrgEmailKind:
    normalized = domain.strip().lower()
    if (
        normalized.endswith(".edu")
        or ".edu." in normalized
        or ".ac." in normalized
        or any(tok in normalized for tok in ("university", "college", "school", "institute", "campus"))
    ):
        return "student"
    return "organizational"


def validate_organizational_email(raw_email: str) -> tuple[str, OrgEmailKind]:
    """Validate that an email belongs to an organizational or student domain, never personal mail."""
    cleaned = raw_email.strip().lower()
    domain = extract_email_domain(cleaned)
    if is_personal_email_domain(domain):
        raise ValueError(
            f"Personal email domain '@{domain}' is not allowed for Sunny scheduling. "
            "Connect your student (.edu/.ac) or organizational (@company) email instead."
        )
    return cleaned, classify_org_email_domain(domain)


def filter_organizational_messages(
    messages: list[dict[str, str]],
) -> tuple[list[dict[str, str]], int]:
    """Filter out personal-domain senders and consumer/personal subjects before Sunny sees anything."""
    approved: list[dict[str, str]] = []
    filtered_count = 0

    for msg in messages:
        sender = str(msg.get("sender") or "").strip().lower()
        subject = str(msg.get("subject") or "").strip()
        body = str(msg.get("body") or "").strip()
        combined_text = f"{subject}\n{body}".lower()

        is_personal_sender = False
        if sender and "@" in sender:
            addr_match = re.search(r"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", sender)
            if addr_match:
                try:
                    domain = extract_email_domain(addr_match.group(1))
                    is_personal_sender = is_personal_email_domain(domain)
                except ValueError:
                    is_personal_sender = True

        looks_like_personal_mail = any(kw in combined_text for kw in _PERSONAL_SUBJECT_KEYWORDS)
        if is_personal_sender or looks_like_personal_mail:
            filtered_count += 1
            continue

        if subject or body:
            entry = {
                "sender": sender or "institutional-notice",
                "subject": subject or "Institutional Schedule Notice",
                "body": body,
            }
            if msg.get("message_id"):
                entry["message_id"] = str(msg["message_id"])
            if msg.get("thread_id"):
                entry["thread_id"] = str(msg["thread_id"])
            approved.append(entry)

    return approved, filtered_count


def compute_notice_fingerprint(
    *,
    sender: str | None = None,
    subject: str | None = None,
    title: str | None = None,
    date_hint: str | None = None,
    external_message_id: str | None = None,
) -> str:
    """Create a stable fingerprint for deduplicating institutional emails and notices."""
    if external_message_id and str(external_message_id).strip():
        raw_key = f"msgid:{str(external_message_id).strip()}|title:{' '.join(str(title or '').lower().split())}"
    else:
        raw_key = "|".join(
            [
                str(sender or "").strip().lower(),
                " ".join(str(subject or "").lower().split()),
                " ".join(str(title or "").lower().split()),
                str(date_hint or "").strip()[:16],
            ]
        )
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:16]


_CANCELLATION_KEYWORDS: tuple[str, ...] = (
    "cancelled",
    "canceled",
    "called off",
    "no class",
    "suspended",
)
_CHANGE_KEYWORDS: tuple[str, ...] = (
    "rescheduled",
    "postponed",
    "shifted",
    "moved to",
    "extended",
    "new deadline",
    "updated time",
    "revised schedule",
)


def classify_notice_change_kind(text: str) -> Literal["new", "updated", "cancelled"]:
    lowered = text.lower()
    if any(kw in lowered for kw in _CANCELLATION_KEYWORDS):
        return "cancelled"
    if any(kw in lowered for kw in _CHANGE_KEYWORDS):
        return "updated"
    return "new"


def detect_notice_impacts_on_tasks(
    *,
    extracted_items: list[dict[str, Any]],
    approved_msgs: list[dict[str, str]],
    existing_tasks: list[dict[str, Any]],
) -> dict[str, Any]:
    """Identify duplicates, notice updates/cancellations, and manual-edit conflicts."""
    existing_by_fp = {
        str(t.get("source_fingerprint")): t
        for t in existing_tasks
        if t.get("source_fingerprint")
    }
    duplicate_items: list[dict[str, Any]] = []
    flagged_tasks: list[dict[str, Any]] = []
    safe_new_items: list[dict[str, Any]] = []

    # First check explicit cancellation/change notices even if they produced 0 time slots
    combined_notice_blobs = [
        f"{m.get('subject', '')}\n{m.get('body', '')}" for m in approved_msgs
    ]

    for item in extracted_items:
        fp = str(
            item.get("source_fingerprint")
            or compute_notice_fingerprint(
                sender=item.get("source_sender"),
                subject=item.get("source_subject"),
                title=item.get("title"),
                date_hint=str(item.get("start") or item.get("deadline") or ""),
                external_message_id=item.get("source_message_id"),
            )
        )
        item["source_fingerprint"] = fp
        if fp in existing_by_fp:
            duplicate_items.append(item)
            continue

        change_kind = str(
            item.get("change_kind")
            or classify_notice_change_kind(
                f"{item.get('source_subject', '')} {item.get('title', '')}"
            )
        )
        item["change_kind"] = change_kind

        item_words = {w for w in re.findall(r"[a-z0-9]+", str(item.get("title") or "").lower()) if len(w) > 2}
        matched_task: dict[str, Any] | None = None
        for existing in existing_tasks:
            if existing.get("status") == "completed":
                continue
            existing_words = {w for w in re.findall(r"[a-z0-9]+", str(existing.get("title") or "").lower()) if len(w) > 2}
            if item_words and existing_words and len(item_words & existing_words) >= max(2, min(len(item_words), len(existing_words))):
                matched_task = existing
                break

        if matched_task is not None:
            is_protected = bool(matched_task.get("manual_edited")) or matched_task.get("priority") == "P0"
            if change_kind in ("cancelled", "updated") or is_protected:
                reason = (
                    f"Notice '{item.get('source_subject') or item.get('title')}' indicates {change_kind} "
                    f"for existing {'manually edited' if matched_task.get('manual_edited') else 'scheduled'} task '{matched_task.get('title')}'."
                )
                flagged_tasks.append(
                    {
                        "task_id": matched_task.get("id"),
                        "task_title": matched_task.get("title"),
                        "change_kind": change_kind,
                        "manual_edited": bool(matched_task.get("manual_edited")),
                        "priority": matched_task.get("priority"),
                        "reason": reason,
                        "proposed_item": item,
                    }
                )
                if is_protected:
                    continue

        safe_new_items.append(item)

    # Also detect message-level cancellations mentioning an existing task even if extractor omitted an item
    flagged_ids = {f.get("task_id") for f in flagged_tasks}
    for idx, blob in enumerate(combined_notice_blobs):
        kind = classify_notice_change_kind(blob)
        if kind == "new":
            continue
        blob_lower = blob.lower()
        subj = approved_msgs[idx].get("subject", "Institutional Notice")
        for existing in existing_tasks:
            if existing.get("status") == "completed" or existing.get("id") in flagged_ids:
                continue
            words = [w for w in re.findall(r"[a-z0-9]+", str(existing.get("title") or "").lower()) if len(w) > 2]
            if len(words) >= 2 and all(w in blob_lower for w in words[:2]):
                flagged_tasks.append(
                    {
                        "task_id": existing.get("id"),
                        "task_title": existing.get("title"),
                        "change_kind": kind,
                        "manual_edited": bool(existing.get("manual_edited")),
                        "priority": existing.get("priority"),
                        "reason": f"Notice '{subj}' reports that '{existing.get('title')}' was {kind}; review before changing your calendar.",
                    }
                )
                flagged_ids.add(existing.get("id"))

    return {
        "safe_items": safe_new_items,
        "duplicate_items": duplicate_items,
        "flagged_tasks": flagged_tasks,
    }


def _parse_ics_datetime(raw_val: str) -> datetime | None:
    val = raw_val.strip()
    if ":" in val:
        val = val.split(":", 1)[-1].strip()
    local_tz = datetime.now().astimezone().tzinfo or UTC
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            dt = datetime.strptime(val, fmt)
            if fmt.endswith("Z"):
                return dt.replace(tzinfo=UTC).astimezone(local_tz)
            return dt.replace(tzinfo=local_tz)
        except ValueError:
            continue
    return None


def parse_ics_events(raw_text: str) -> list[dict[str, Any]]:
    """Deterministically extract VEVENT items from institutional/academic .ics calendar feeds."""
    if "BEGIN:VEVENT" not in raw_text.upper():
        return []

    events: list[dict[str, Any]] = []
    blocks = re.split(r"BEGIN:VEVENT", raw_text, flags=re.IGNORECASE)[1:]
    for block in blocks:
        end_idx = block.upper().find("END:VEVENT")
        chunk = block[:end_idx] if end_idx != -1 else block
        summary = ""
        dtstart: datetime | None = None
        dtend: datetime | None = None
        for line in chunk.splitlines():
            upper = line.upper()
            if upper.startswith("SUMMARY:"):
                summary = line.split(":", 1)[1].strip()
            elif upper.startswith("DTSTART"):
                dtstart = _parse_ics_datetime(line)
            elif upper.startswith("DTEND"):
                dtend = _parse_ics_datetime(line)
        if summary and dtstart is not None:
            resolved_end = dtend or (dtstart + timedelta(minutes=60))
            duration = max(15, int((resolved_end - dtstart).total_seconds() // 60))
            events.append(
                {
                    "title": summary[:160],
                    "start": dtstart.isoformat(),
                    "end": resolved_end.isoformat(),
                    "deadline": None,
                    "duration_minutes": duration,
                    "priority": "P1",
                    "source_subject": "Institutional ICS Feed",
                }
            )
    return events


def _extract_json_array_object(raw: str) -> dict[str, Any]:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    start_idx = cleaned.find("{")
    end_idx = cleaned.rfind("}")
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        cleaned = cleaned[start_idx : end_idx + 1]
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object.")
    return data


async def extract_schedule_items_from_notifications(
    *,
    notifications: list[Any],
    existing_tasks: list[dict[str, Any]],
    ai_provider: AIProviderService | None = None,
) -> list[dict[str, Any]]:
    """Scan the last 7 days of notifications for actionable deadlines not yet scheduled."""
    now_dt = datetime.now(UTC)
    cutoff = now_dt - timedelta(days=7)
    existing_titles = {str(t.get("title") or "").strip().lower() for t in existing_tasks}

    ignore_title_markers = (
        "unlocked in moki studio",
        "milestone spin reward",
        "daily target cleared",
        "focus session complete",
        "invite welcome bonus",
        "referral reward unlocked",
        "secret agent unlocked",
        "weekly plan applied",
        "weekly plan ready",
        "institutional schedule proposal ready",
    )

    candidate_notifs: list[dict[str, str]] = []
    for item in notifications:
        created = getattr(item, "created_at", None)
        if isinstance(created, datetime):
            created_utc = created if created.tzinfo else created.replace(tzinfo=UTC)
            if created_utc < cutoff:
                continue
        title = str(getattr(item, "title", "") or "").strip()
        message = str(getattr(item, "message", "") or "").strip()
        if not title and not message:
            continue
        if title.lower() in ignore_title_markers:
            continue
        if any(kw in f"{title}\n{message}".lower() for kw in _PERSONAL_SUBJECT_KEYWORDS):
            continue
        if getattr(item, "related_task_id", None):
            continue
        candidate_notifs.append({"title": title, "message": message})

    if not candidate_notifs:
        return []

    if ai_provider is not None and ai_provider.is_configured():
        now_iso = datetime.now().astimezone().isoformat(timespec="seconds")
        system_prompt = (
            "You are Sunny. Inspect ONLY these recent 7-day workspace notifications and extract "
            "ONLY genuine actionable deadlines, exams, submissions, or meetings worth putting on a calendar. "
            f"Current datetime: {now_iso}. "
            "Ignore pure confirmations, casual FYIs, or already-scheduled items. "
            'Return JSON only: {"items":[{"title":"...","start":"ISO-8601 or null","end":"ISO-8601 or null","deadline":"ISO-8601 or null","duration_minutes":60,"priority":"P0|P1|P2","source_subject":"Recent Notification"}]}'
        )
        try:
            res = await ai_provider.generate_text(
                system_prompt=system_prompt,
                user_prompt=json.dumps(
                    {
                        "notifications": candidate_notifs[:12],
                        "existing_task_titles": list(existing_titles)[:15],
                    },
                    ensure_ascii=False,
                ),
                temperature=0.1,
            )
            parsed = _extract_json_array_object(res.text)
            items: list[dict[str, Any]] = []
            for raw_item in parsed.get("items") or []:
                if not isinstance(raw_item, dict):
                    continue
                t_name = str(raw_item.get("title") or "").strip()
                if not t_name or t_name.lower() in existing_titles:
                    continue
                items.append(
                    {
                        "title": t_name[:160],
                        "start": raw_item.get("start"),
                        "end": raw_item.get("end"),
                        "deadline": raw_item.get("deadline"),
                        "duration_minutes": int(raw_item.get("duration_minutes") or 60),
                        "priority": raw_item.get("priority") if raw_item.get("priority") in ("P0", "P1", "P2") else "P1",
                        "source_subject": "Recent Notification Deadline",
                    }
                )
            return items
        except Exception:
            return []

    return []


async def extract_schedule_items_from_org_sources(
    *,
    messages: list[dict[str, str]],
    ics_or_notice_text: str,
    connected_email: str,
    existing_tasks: list[dict[str, Any]],
    ai_provider: AIProviderService | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Filter personal emails cleanly and extract student/organizational schedule proposals."""
    combined_messages = list(messages)
    cleaned_raw = ics_or_notice_text.strip()
    ics_events: list[dict[str, Any]] = []
    if cleaned_raw:
        ics_events = parse_ics_events(cleaned_raw)
        if not ics_events:
            combined_messages.append(
                {
                    "sender": f"notice@{extract_email_domain(connected_email)}",
                    "subject": "Organizational / Student Notice",
                    "body": cleaned_raw,
                }
            )

    approved_msgs, filtered_personal_count = filter_organizational_messages(combined_messages)
    extracted: list[dict[str, Any]] = list(ics_events)
    for ev in extracted:
        ev.setdefault("source_sender", connected_email)
        ev.setdefault("source_message_id", None)
        ev.setdefault("change_kind", classify_notice_change_kind(str(ev.get("title") or "")))
        ev["source_fingerprint"] = compute_notice_fingerprint(
            sender=ev.get("source_sender"),
            subject=ev.get("source_subject"),
            title=ev.get("title"),
            date_hint=str(ev.get("start") or ev.get("deadline") or ""),
        )

    if approved_msgs and ai_provider is not None and ai_provider.is_configured():
        now_iso = datetime.now().astimezone().isoformat(timespec="seconds")
        system_prompt = (
            "You are Sunny, MOKI's academic and organizational schedule planner. "
            f"Analyze ONLY these verified institutional/organizational messages for {connected_email}. "
            f"Current datetime: {now_iso}. "
            "Extract concrete classes, exams, meetings, shifts, cancellations, postponements, or assignment deadlines into JSON only:\n"
            '{"items":[{"title":"...", "start":"ISO-8601 or null", "end":"ISO-8601 or null", '
            '"deadline":"ISO-8601 or null", "duration_minutes":60, "priority":"P0|P1|P2", '
            '"change_kind":"new|updated|cancelled", "source_subject":"...", "source_message_id":"..."}]}\n'
            "If an item has a concrete date/time, provide start and end (using 60m duration if end unspecified). "
            "If it is only a deadline, leave start/end null and set deadline. "
            "If a notice cancels or reschedules an event, set change_kind='cancelled' or 'updated'. Never invent events."
        )
        candidate_msgs = approved_msgs[:15]
        existing_titles = [t.get("title") for t in existing_tasks[:20]]
        seen_keys: set[tuple[str, str]] = {
            (str(it.get("source_fingerprint") or ""), str(it.get("change_kind") or "new"))
            for it in extracted
            if it.get("source_fingerprint")
        }
        batch_size = 5
        for batch_start in range(0, len(candidate_msgs), batch_size):
            batch = candidate_msgs[batch_start : batch_start + batch_size]
            compact_batch = [
                {
                    "message_id": str(m.get("message_id") or "")[:120],
                    "sender": str(m.get("sender") or "")[:160],
                    "subject": str(m.get("subject") or "")[:180],
                    "received_at": str(m.get("received_at") or "")[:64],
                    "body": str(m.get("body") or "")[:900],
                }
                for m in batch
            ]
            user_prompt = json.dumps(
                {
                    "approved_org_messages": compact_batch,
                    "existing_task_titles": existing_titles,
                },
                ensure_ascii=False,
            )
            try:
                ai_res = await ai_provider.generate_text(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=0.1,
                )
                parsed = _extract_json_array_object(ai_res.text)
                msg_by_id = {m.get("message_id"): m for m in batch if m.get("message_id")}
                for item in parsed.get("items") or []:
                    if not isinstance(item, dict) or not str(item.get("title") or "").strip():
                        continue
                    msg_id = item.get("source_message_id")
                    src_msg = msg_by_id.get(msg_id) if msg_id else (batch[0] if batch else None)
                    sender_val = (src_msg or {}).get("sender") or connected_email
                    subj_val = str(item.get("source_subject") or (src_msg or {}).get("subject") or "Organizational Email")[:120]
                    raw_kind = str(item.get("change_kind") or "").lower()
                    change_kind = (
                        raw_kind
                        if raw_kind in ("new", "updated", "cancelled")
                        else classify_notice_change_kind(f"{subj_val} {item['title']}")
                    )
                    fp = compute_notice_fingerprint(
                        sender=sender_val,
                        subject=subj_val,
                        title=str(item["title"]),
                        date_hint=str(item.get("start") or item.get("deadline") or ""),
                        external_message_id=str(msg_id) if msg_id else None,
                    )
                    dedup_key = (fp, change_kind)
                    if dedup_key in seen_keys:
                        continue
                    seen_keys.add(dedup_key)
                    extracted.append(
                        {
                            "title": str(item["title"]).strip()[:160],
                            "start": item.get("start"),
                            "end": item.get("end"),
                            "deadline": item.get("deadline"),
                            "duration_minutes": int(item.get("duration_minutes") or 60),
                            "priority": item.get("priority") if item.get("priority") in ("P0", "P1", "P2") else "P1",
                            "source_subject": subj_val,
                            "source_sender": sender_val,
                            "source_message_id": str(msg_id) if msg_id else None,
                            "source_fingerprint": fp,
                            "change_kind": change_kind,
                        }
                    )
            except Exception as exc:
                logger.warning(
                    "AI notice extraction failed for batch starting at %d (%s): %s",
                    batch_start,
                    type(exc).__name__,
                    exc,
                )

    return extracted, filtered_personal_count
