"""Scout web research agent powered by the Tavily Search API."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from typing import Any

import httpx

from app.services.ai_provider import AIProviderError, AIProviderService

logger = logging.getLogger(__name__)

TAVILY_SEARCH_URL = "https://api.tavily.com/search"


class ScoutConfigurationError(RuntimeError):
    """Raised when Tavily search credentials are not configured."""


class ScoutExecutionError(RuntimeError):
    """Raised when the Tavily web search fails or returns invalid data."""


@dataclass(frozen=True, slots=True)
class ScoutSource:
    """Verified web source returned by Tavily."""

    title: str
    url: str
    content: str


@dataclass(frozen=True, slots=True)
class ScoutReport:
    """Structured research report grounded in Tavily search results."""

    answer: str
    sources: list[ScoutSource]


def _truncate_snippet(text: str, max_chars: int = 400) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 1].rstrip() + "…"


class ScoutAgent:
    """Performs real web research via Tavily and formats a concise cited report."""

    def __init__(
        self,
        *,
        tavily_api_key: str | None = None,
        ai_provider: AIProviderService | None = None,
        max_results: int = 5,
        timeout_seconds: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._tavily_api_key = tavily_api_key.strip() if tavily_api_key else None
        self._ai_provider = ai_provider
        self._max_results = max(1, min(max_results, 10))
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    def _build_client(self) -> httpx.AsyncClient:
        kwargs: dict[str, Any] = {"timeout": self._timeout_seconds}
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.AsyncClient(**kwargs)

    async def research(
        self,
        query: str,
        *,
        preferences: dict[str, Any] | None = None,
    ) -> ScoutReport:
        """Search the web for ``query`` via Tavily and return a grounded report."""
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("Research question must not be blank.")

        if not self._tavily_api_key:
            raise ScoutConfigurationError(
                "Tavily web search is not configured. Set TAVILY_API_KEY on the backend."
            )

        payload = {
            "query": cleaned_query,
            "search_depth": "basic",
            "max_results": self._max_results,
            "include_answer": True,
            "include_raw_content": False,
        }

        try:
            async with self._build_client() as client:
                response = await client.post(
                    TAVILY_SEARCH_URL,
                    headers={
                        "Authorization": f"Bearer {self._tavily_api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise ScoutExecutionError(
                "Web search timed out while contacting Tavily."
            ) from exc
        except httpx.HTTPError as exc:
            raise ScoutExecutionError(
                f"Web search failed ({type(exc).__name__})."
            ) from exc

        if response.status_code == 401 or response.status_code == 403:
            raise ScoutExecutionError(
                "Tavily rejected the configured API credentials."
            )
        if response.status_code >= 400:
            raise ScoutExecutionError(
                f"Tavily web search failed with HTTP {response.status_code}."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise ScoutExecutionError("Tavily returned invalid JSON.") from exc

        if not isinstance(data, dict):
            raise ScoutExecutionError("Tavily returned an unexpected response shape.")

        raw_results = data.get("results") or []
        if not isinstance(raw_results, list):
            raise ScoutExecutionError("Tavily results field must be a list.")

        sources: list[ScoutSource] = []
        for item in raw_results[: self._max_results]:
            if not isinstance(item, dict):
                continue
            raw_url = item.get("url")
            if not isinstance(raw_url, str) or not raw_url.strip():
                continue
            url = raw_url.strip()
            raw_title = item.get("title")
            title = (
                raw_title.strip()
                if isinstance(raw_title, str) and raw_title.strip()
                else url
            )
            raw_content = item.get("content")
            content = (
                _truncate_snippet(raw_content)
                if isinstance(raw_content, str) and raw_content.strip()
                else ""
            )
            sources.append(ScoutSource(title=title, url=url, content=content))

        tavily_answer = data.get("answer")
        cleaned_tavily_answer = (
            tavily_answer.strip()
            if isinstance(tavily_answer, str) and tavily_answer.strip()
            else ""
        )

        if not sources and not cleaned_tavily_answer:
            return ScoutReport(
                answer=(
                    "Summary\n"
                    f"Tavily search completed for \"{cleaned_query}\", but no matching web sources were found.\n\n"
                    "Key findings\n"
                    "- No verified sources were returned for this query."
                ),
                sources=[],
            )

        synthesized = await self._synthesize_summary_and_findings(
            query=cleaned_query,
            tavily_answer=cleaned_tavily_answer,
            sources=sources,
            preferences=preferences,
        )
        return ScoutReport(answer=synthesized, sources=sources)

    async def _synthesize_summary_and_findings(
        self,
        *,
        query: str,
        tavily_answer: str,
        sources: list[ScoutSource],
        preferences: dict[str, Any] | None = None,
    ) -> str:
        """Build a concise report strictly grounded in retrieved Tavily results."""
        if self._ai_provider is not None and self._ai_provider.is_configured() and sources:
            evidence_payload = [
                {"title": s.title, "url": s.url, "content": s.content}
                for s in sources
            ]
            pref_lines: list[str] = []
            if preferences:
                depth = preferences.get("research_depth")
                quality = preferences.get("source_quality")
                interests = preferences.get("research_interests")
                if depth:
                    pref_lines.append(f"Preferred depth: {depth}.")
                if quality:
                    pref_lines.append(f"Source preference: {quality}.")
                if isinstance(interests, list) and interests:
                    pref_lines.append(f"User domain context: {', '.join(str(x) for x in interests[:5])}.")
            pref_guidance = ("\n" + " ".join(pref_lines)) if pref_lines else ""
            system_prompt = (
                "You are Scout, a careful research assistant. "
                "Write a concise, factual research report using ONLY the provided Tavily search results. "
                "Never invent sources, URLs, statistics, or citations. "
                "Format your response with exact section headings:\n"
                "Summary\n"
                "<2-4 sentences summarizing what the sources establish>\n\n"
                "Key findings\n"
                "- <concise bullet point citing source title>\n\n"
                "Sources\n"
                "- <Title> (<URL>): <brief relevant extracted detail>"
                + pref_guidance
            )
            user_prompt = (
                f"Question: {query}\n"
                f"Tavily answer hint: {tavily_answer or 'None'}\n"
                f"Verified search results JSON:\n{json.dumps(evidence_payload, ensure_ascii=False)}"
            )
            try:
                ai_result = await self._ai_provider.generate_text(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=0.2,
                )
                if ai_result.text:
                    return ai_result.text
            except AIProviderError as exc:
                logger.warning("Scout AI synthesis unavailable (%s); using Tavily summary.", type(exc).__name__)

        return self._format_direct_report(
            query=query,
            tavily_answer=tavily_answer,
            sources=sources,
        )

    @staticmethod
    def _format_direct_report(
        *,
        query: str,
        tavily_answer: str,
        sources: list[ScoutSource],
    ) -> str:
        summary = tavily_answer
        if not summary:
            top_snippets = [s.content for s in sources[:2] if s.content]
            summary = (
                " ".join(top_snippets)
                if top_snippets
                else f"Retrieved {len(sources)} source(s) for \"{query}\"."
            )

        findings_lines: list[str] = []
        for source in sources:
            snippet = source.content or "Relevant source retrieved without a text snippet."
            findings_lines.append(f"- {source.title}: {snippet}")

        source_lines: list[str] = []
        for source in sources:
            detail = f": {source.content}" if source.content else ""
            source_lines.append(f"- {source.title} ({source.url}){detail}")

        parts = [f"Summary\n{summary}"]
        if findings_lines:
            parts.append("Key findings\n" + "\n".join(findings_lines))
        if source_lines:
            parts.append("Sources\n" + "\n".join(source_lines))
        return "\n\n".join(parts)
