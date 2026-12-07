"""Scoped read-only Gmail OAuth 2.0 client and incremental notice synchronization."""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parseaddr
import html as html_lib
import re
import secrets
from typing import Any
from urllib.parse import urlencode

import httpx

from app.services.org_mail import validate_organizational_email

GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GOOGLE_OAUTH_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_API_BASE_URL = "https://gmail.googleapis.com/gmail/v1/users/me"

DEFAULT_NOTICE_QUERY = (
    "newer_than:30d ("
    "deadline OR exam OR assignment OR quiz OR submission OR lab OR lecture OR "
    "schedule OR rescheduled OR postponed OR cancelled OR canceled OR syllabus"
    ")"
)


class GmailError(RuntimeError):
    """Base error for Gmail OAuth or sync failures."""


class GmailNotConfiguredError(GmailError):
    """Raised when Google Gmail OAuth client credentials are not configured."""


class GmailAuthorizationError(GmailError):
    """Raised when Gmail OAuth consent/token state is missing, expired, or invalid domain."""


class GmailSyncError(GmailError):
    """Raised when Gmail REST API fails transiently or returns an unusable response."""


@dataclass(slots=True)
class GmailTokenBundle:
    access_token: str
    refresh_token: str | None
    scope: str
    expires_at: datetime
    email: str
    frontend_origin: str | None = None


def _decode_base64url(data: str) -> str:
    padded = data + "=" * ((4 - len(data) % 4) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
    except Exception:
        return ""


def _html_to_plain_text(raw_html: str) -> str:
    cleaned = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", " ", raw_html)
    cleaned = re.sub(r"(?i)<(br|p|div|tr|li|h[1-6])\b[^>]*>", "\n", cleaned)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html_lib.unescape(cleaned)
    cleaned = re.sub(r"[ \t\r\f\v]+", " ", cleaned)
    cleaned = re.sub(r"\n\s*\n+", "\n", cleaned)
    return cleaned.strip()


def _collect_mime_bodies(
    payload: dict[str, Any],
    plain_chunks: list[str],
    html_chunks: list[str],
) -> None:
    mime = str(payload.get("mimeType") or "").lower()
    body = payload.get("body")
    if isinstance(body, dict) and isinstance(body.get("data"), str) and body["data"]:
        decoded = _decode_base64url(body["data"])
        if decoded.strip():
            if mime == "text/html":
                html_chunks.append(decoded)
            elif not mime.startswith("multipart/"):
                plain_chunks.append(decoded)

    parts = payload.get("parts")
    if isinstance(parts, list):
        for part in parts:
            if isinstance(part, dict):
                _collect_mime_bodies(part, plain_chunks, html_chunks)


def _extract_body_from_payload(payload: dict[str, Any]) -> str:
    plain_chunks: list[str] = []
    html_chunks: list[str] = []
    _collect_mime_bodies(payload, plain_chunks, html_chunks)
    if plain_chunks:
        return "\n".join(plain_chunks)
    if html_chunks:
        return _html_to_plain_text("\n".join(html_chunks))
    return ""


class GmailNoticeService:
    """Handles strictly scoped read-only Gmail OAuth + incremental notice ingestion."""

    def __init__(
        self,
        *,
        client_id: str | None = None,
        client_secret: str | None = None,
        redirect_uri: str | None = None,
        scope: str = GMAIL_READONLY_SCOPE,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client_id = (client_id or "").strip() or None
        self._client_secret = (client_secret or "").strip() or None
        self._redirect_uri = (redirect_uri or "").strip() or None
        # Enforce read-only scope strictly even if misconfigured.
        cleaned_scope = (scope or "").strip()
        self._scope = GMAIL_READONLY_SCOPE if "readonly" in cleaned_scope or not cleaned_scope else GMAIL_READONLY_SCOPE
        self._transport = transport
        self._pending_states: dict[str, tuple[str, str, datetime, str | None]] = {}
        self._tokens: dict[str, GmailTokenBundle] = {}
        self._lock = asyncio.Lock()

    @property
    def redirect_uri(self) -> str | None:
        return self._redirect_uri

    def is_configured(self) -> bool:
        return bool(self._client_id and self._client_secret and self._redirect_uri)

    def missing_config_details(self) -> list[str]:
        missing: list[str] = []
        if not self._client_id:
            missing.append("GOOGLE_OAUTH_CLIENT_ID")
        if not self._client_secret:
            missing.append("GOOGLE_OAUTH_CLIENT_SECRET")
        if not self._redirect_uri:
            missing.append("GOOGLE_GMAIL_REDIRECT_URI")
        return missing

    def _build_client(self) -> httpx.AsyncClient:
        kwargs: dict[str, Any] = {"timeout": 15.0}
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.AsyncClient(**kwargs)

    async def create_authorization_url(
        self,
        *,
        user_id: str,
        work_email: str,
        frontend_origin: str | None = None,
    ) -> tuple[str, str]:
        if not self.is_configured():
            missing = ", ".join(self.missing_config_details())
            raise GmailNotConfiguredError(
                f"Gmail read-only OAuth is not configured on this server (missing: {missing}). "
                "Google Sign-In alone does not grant Gmail access; configure OAuth credentials or import .ics/notice text manually."
            )
        verified_email, _ = validate_organizational_email(work_email)
        state = secrets.token_urlsafe(24)
        expires_at = datetime.now(UTC) + timedelta(minutes=15)
        async with self._lock:
            now = datetime.now(UTC)
            self._pending_states = {
                k: v for k, v in self._pending_states.items() if v[2] > now
            }
            self._pending_states[state] = (user_id, verified_email, expires_at, frontend_origin)

        params = {
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            "scope": self._scope,
            "access_type": "offline",
            "include_granted_scopes": "false",
            "prompt": "consent",
            "login_hint": verified_email,
            "state": state,
        }
        return f"{GOOGLE_OAUTH_AUTHORIZE_URL}?{urlencode(params)}", state

    async def peek_state_origin(self, state: str | None) -> str | None:
        if not state:
            return None
        async with self._lock:
            entry = self._pending_states.get(state)
            return entry[3] if entry is not None else None

    async def complete_oauth_callback(
        self,
        *,
        code: str,
        state: str,
    ) -> tuple[str, GmailTokenBundle]:
        if not self.is_configured():
            raise GmailNotConfiguredError("Gmail OAuth credentials are not configured.")

        async with self._lock:
            entry = self._pending_states.pop(state, None)
        if entry is None:
            raise GmailAuthorizationError("Invalid or expired Gmail OAuth state token.")
        user_id, expected_email, expires_at, frontend_origin = entry
        if datetime.now(UTC) > expires_at:
            raise GmailAuthorizationError("Gmail OAuth state expired. Please restart authorization.")

        try:
            async with self._build_client() as client:
                token_resp = await client.post(
                    GOOGLE_OAUTH_TOKEN_URL,
                    data={
                        "code": code,
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "redirect_uri": self._redirect_uri,
                        "grant_type": "authorization_code",
                    },
                )
        except httpx.HTTPError as exc:
            raise GmailSyncError("Failed to contact Google OAuth token endpoint.") from exc

        if token_resp.status_code >= 400:
            raise GmailAuthorizationError("Google OAuth rejected the authorization code.")

        token_data = token_resp.json()
        access_token = str(token_data.get("access_token") or "").strip()
        if not access_token:
            raise GmailAuthorizationError("Google OAuth response did not include an access token.")

        granted_scope = str(token_data.get("scope") or self._scope)
        expires_in = int(token_data.get("expires_in") or 3600)
        refresh_token = str(token_data.get("refresh_token") or "").strip() or None

        profile_email = await self._fetch_mailbox_email(access_token, fallback=expected_email)
        verified_email, _ = validate_organizational_email(profile_email)

        bundle = GmailTokenBundle(
            access_token=access_token,
            refresh_token=refresh_token,
            scope=granted_scope,
            expires_at=datetime.now(UTC) + timedelta(seconds=max(60, expires_in - 30)),
            email=verified_email,
            frontend_origin=frontend_origin,
        )
        async with self._lock:
            self._tokens[user_id] = bundle
        return user_id, bundle

    async def _fetch_mailbox_email(self, access_token: str, *, fallback: str) -> str:
        try:
            async with self._build_client() as client:
                resp = await client.get(
                    f"{GMAIL_API_BASE_URL}/profile",
                    headers={"Authorization": f"Bearer {access_token}"},
                )
            if resp.is_success:
                data = resp.json()
                addr = str(data.get("emailAddress") or "").strip().lower()
                if addr:
                    return addr
        except httpx.HTTPError:
            pass
        return fallback

    async def disconnect_user(self, user_id: str) -> None:
        async with self._lock:
            self._tokens.pop(user_id, None)

    async def has_active_token(self, user_id: str) -> bool:
        async with self._lock:
            return user_id in self._tokens

    async def _get_valid_access_token(self, user_id: str) -> GmailTokenBundle:
        async with self._lock:
            bundle = self._tokens.get(user_id)
        if bundle is None:
            raise GmailAuthorizationError(
                "Gmail read-only OAuth is not connected yet. Authorize your student/organizational inbox first."
            )
        if datetime.now(UTC) < bundle.expires_at:
            return bundle
        if not bundle.refresh_token or not self.is_configured():
            raise GmailAuthorizationError("Gmail OAuth session expired; please re-authorize read-only access.")

        try:
            async with self._build_client() as client:
                resp = await client.post(
                    GOOGLE_OAUTH_TOKEN_URL,
                    data={
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "refresh_token": bundle.refresh_token,
                        "grant_type": "refresh_token",
                    },
                )
        except httpx.HTTPError as exc:
            raise GmailSyncError("Failed to refresh Gmail access token.") from exc

        if resp.status_code >= 400:
            raise GmailAuthorizationError("Gmail refresh token revoked or expired; please reconnect.")

        payload = resp.json()
        new_token = str(payload.get("access_token") or "").strip()
        if not new_token:
            raise GmailAuthorizationError("Gmail token refresh returned an empty access token.")

        refreshed = GmailTokenBundle(
            access_token=new_token,
            refresh_token=bundle.refresh_token,
            scope=str(payload.get("scope") or bundle.scope),
            expires_at=datetime.now(UTC) + timedelta(seconds=max(60, int(payload.get("expires_in") or 3600) - 30)),
            email=bundle.email,
        )
        async with self._lock:
            self._tokens[user_id] = refreshed
        return refreshed

    async def fetch_incremental_notices(
        self,
        *,
        user_id: str,
        last_history_id: str | None = None,
        max_messages: int = 15,
    ) -> tuple[list[dict[str, str]], str | None, str]:
        """Fetch recent institutional notices incrementally using Gmail History API or fallback query.

        Returns ``(messages, latest_history_id, sync_mode)``.
        """
        bundle = await self._get_valid_access_token(user_id)
        headers = {"Authorization": f"Bearer {bundle.access_token}"}

        message_ids: list[str] = []
        latest_history_id: str | None = last_history_id
        sync_mode = "query"

        try:
            async with self._build_client() as client:
                if last_history_id:
                    hist_resp = await client.get(
                        f"{GMAIL_API_BASE_URL}/history",
                        params={
                            "startHistoryId": last_history_id,
                            "historyTypes": "messageAdded",
                            "maxResults": max_messages,
                        },
                        headers=headers,
                    )
                    if hist_resp.status_code == 200:
                        hist_data = hist_resp.json()
                        latest_history_id = str(hist_data.get("historyId") or last_history_id)
                        sync_mode = "history_incremental"
                        for record in hist_data.get("history") or []:
                            for added in record.get("messagesAdded") or []:
                                msg_meta = added.get("message") or {}
                                mid = str(msg_meta.get("id") or "").strip()
                                if mid and mid not in message_ids:
                                    message_ids.append(mid)
                    elif hist_resp.status_code != 404:
                        raise GmailSyncError(f"Gmail history sync failed (HTTP {hist_resp.status_code}).")

                if sync_mode != "history_incremental":
                    list_resp = await client.get(
                        f"{GMAIL_API_BASE_URL}/messages",
                        params={"q": DEFAULT_NOTICE_QUERY, "maxResults": max_messages},
                        headers=headers,
                    )
                    if list_resp.status_code == 401:
                        raise GmailAuthorizationError("Gmail access token is no longer valid.")
                    if list_resp.status_code >= 400:
                        raise GmailSyncError(f"Gmail messages list failed (HTTP {list_resp.status_code}).")
                    list_data = list_resp.json()
                    for item in list_data.get("messages") or []:
                        mid = str(item.get("id") or "").strip()
                        if mid and mid not in message_ids:
                            message_ids.append(mid)

                    prof_resp = await client.get(f"{GMAIL_API_BASE_URL}/profile", headers=headers)
                    if prof_resp.is_success:
                        latest_history_id = str(prof_resp.json().get("historyId") or latest_history_id or "") or latest_history_id

                notices: list[dict[str, str]] = []
                for mid in message_ids[:max_messages]:
                    msg_resp = await client.get(
                        f"{GMAIL_API_BASE_URL}/messages/{mid}",
                        params={"format": "full"},
                        headers=headers,
                    )
                    if not msg_resp.is_success:
                        continue
                    msg_json = msg_resp.json()
                    payload = msg_json.get("payload") or {}
                    raw_headers = {
                        str(h.get("name") or "").lower(): str(h.get("value") or "")
                        for h in payload.get("headers") or []
                        if isinstance(h, dict)
                    }
                    _, parsed_sender = parseaddr(raw_headers.get("from", ""))
                    sender = (parsed_sender or raw_headers.get("from", "")).strip().lower()
                    subject = raw_headers.get("subject", "Institutional Notice").strip()
                    body = _extract_body_from_payload(payload) or str(msg_json.get("snippet") or "")
                    notices.append(
                        {
                            "message_id": mid,
                            "thread_id": str(msg_json.get("threadId") or ""),
                            "sender": sender,
                            "subject": subject,
                            "body": body[:1600],
                            "received_at": raw_headers.get("date", ""),
                        }
                    )
                    if msg_json.get("historyId") and (
                        not latest_history_id or int(str(msg_json["historyId"])) > int(latest_history_id)
                    ):
                        latest_history_id = str(msg_json["historyId"])

                return notices, latest_history_id, sync_mode
        except GmailError:
            raise
        except httpx.HTTPError as exc:
            raise GmailSyncError("Unable to reach Gmail API for incremental notice sync.") from exc
