"""Shared reliability layer: error classification, secret-safe messages, and bounded retries."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import logging
import random
from typing import Any, Literal, TypeVar

import httpx

logger = logging.getLogger(__name__)

T = TypeVar("T")

ErrorCategory = Literal[
    "transient_network",
    "rate_limit",
    "provider_unavailable",
    "database_error",
    "validation_error",
    "auth_error",
    "configuration_error",
    "unknown",
]


@dataclass(frozen=True, slots=True)
class ClassifiedError:
    category: ErrorCategory
    retryable: bool
    user_message: str


def classify_error(exc: BaseException) -> ClassifiedError:
    """Classify an exception cleanly without leaking secrets or stack traces."""
    msg = str(exc)
    lower = msg.lower()
    exc_name = type(exc).__name__.lower()

    if isinstance(exc, (asyncio.TimeoutError, httpx.TimeoutException, TimeoutError)):
        return ClassifiedError(
            category="transient_network",
            retryable=True,
            user_message="A downstream service took too long to respond. Retrying safely or falling back.",
        )

    if isinstance(exc, httpx.HTTPStatusError):
        status_code = exc.response.status_code
        if status_code == 429:
            return ClassifiedError(
                category="rate_limit",
                retryable=True,
                user_message="The AI crew is temporarily busy. Please try again in a few moments.",
            )
        if status_code >= 500:
            return ClassifiedError(
                category="provider_unavailable",
                retryable=True,
                user_message="A connected service is temporarily unavailable. Please try again shortly.",
            )
        if status_code in (401, 403):
            return ClassifiedError(
                category="auth_error",
                retryable=False,
                user_message="Your session or service authorization needs a quick refresh. Please sign in again.",
            )
        if status_code == 409:
            return ClassifiedError(
                category="database_error",
                retryable=False,
                user_message="A conflict occurred while saving that item. Please try again or adjust the details.",
            )
        return ClassifiedError(
            category="validation_error",
            retryable=False,
            user_message="Some details couldn't be saved as entered. Please check the fields and try again.",
        )

    if isinstance(exc, httpx.HTTPError):
        return ClassifiedError(
            category="transient_network",
            retryable=True,
            user_message="Transient network failure reaching external service.",
        )

    if "http 429" in lower or "rate limit" in lower:
        return ClassifiedError(
            category="rate_limit",
            retryable=True,
            user_message="Provider rate limit encountered.",
        )

    if any(tok in lower for tok in ("http 500", "http 502", "http 503", "http 504", "timeout")):
        return ClassifiedError(
            category="provider_unavailable",
            retryable=True,
            user_message="Upstream service temporarily unavailable.",
        )

    if any(tok in lower for tok in ("not configured", "api_key", "credentials", "missing")):
        return ClassifiedError(
            category="configuration_error",
            retryable=False,
            user_message=msg if len(msg) <= 220 else "Required service credentials are not configured.",
        )

    if any(tok in lower for tok in ("supabase", "postgrest", "database", "pgrst", "http://", "https://")):
        return ClassifiedError(
            category="database_error",
            retryable=False,
            user_message="We couldn't save that change to your workspace just now. Please try again in a moment.",
        )

    if isinstance(exc, (ValueError, KeyError, TypeError)) or "validation" in exc_name:
        safe_msg = msg if len(msg) <= 220 and "http://" not in lower and "https://" not in lower else "Some details could not be validated. Please try phrasing that differently."
        return ClassifiedError(
            category="validation_error",
            retryable=False,
            user_message=safe_msg,
        )

    return ClassifiedError(
        category="unknown",
        retryable=False,
        user_message="Moki hit a temporary hiccup completing that step. Please try again.",
    )


def sanitize_user_facing_error(exc: BaseException) -> str:
    """Return a clean, user-friendly message without leaking URLs, tokens, or stack details."""
    return classify_error(exc).user_message


async def run_with_bounded_retry(
    factory: Callable[[], Awaitable[T]],
    *,
    max_retries: int = 2,
    base_delay_seconds: float = 0.25,
    operation: str = "operation",
    extra: dict[str, Any] | None = None,
) -> T:
    """Retry transient failures with bounded jitter; never retry validation or non-retryable errors."""
    attempts = max(1, 1 + max_retries)
    last_exc: BaseException | None = None
    for idx in range(attempts):
        try:
            return await factory()
        except asyncio.CancelledError:
            raise
        except BaseException as exc:
            last_exc = exc
            classified = classify_error(exc)
            if not classified.retryable or idx >= attempts - 1:
                raise
            delay = base_delay_seconds * (2**idx) + random.uniform(0.0, 0.1)
            logger.warning(
                "Transient failure in %s (%s), retry %s/%s in %.2fs",
                operation,
                classified.category,
                idx + 1,
                attempts - 1,
                delay,
                extra=extra,
            )
            await asyncio.sleep(delay)

    assert last_exc is not None
    raise last_exc
