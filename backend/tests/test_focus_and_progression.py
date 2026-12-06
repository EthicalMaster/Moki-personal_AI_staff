"""Tests for Track B: Focus Arena, Moki Coins, Streaks, Wardrobe/Themes, Sage unlock, and Referrals."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
import json
import random
from typing import Any

from fastapi.testclient import TestClient
import httpx
import pytest

from app.agents.sage import SageAgent
from app.config import Settings
from app.main import create_app
from app.services.ai_provider import AIProviderService
from app.services.progression import (
    ALL_THEMES_OWNED_FALLBACK_COINS,
    DAILY_TARGET_REWARD_COINS,
    REFERRED_FRIEND_COINS_REWARD,
    REFERRER_COINS_REWARD,
    SAGE_REQUIRED_COINS,
    SAGE_REQUIRED_STREAK,
    TASK_COMPLETION_COIN_REWARD,
    THEME_ITEM_IDS,
    ProgressionService,
)
from app.storage.progression import InMemoryProgressionStore, SupabaseProgressionStore
from tests.conftest import auth_headers


def _make_service(min_ratio: float = 0.8) -> tuple[ProgressionService, InMemoryProgressionStore]:
    store = InMemoryProgressionStore()
    service = ProgressionService(
        store=store,
        min_completion_ratio=min_ratio,
        rng=random.Random(7),
    )
    return service, store


def test_focus_session_anticheat_completion_streak_and_spin_ticket() -> None:
    async def _run() -> None:
        service, _ = _make_service(min_ratio=0.8)
        t0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)

        # Start 25m focus session and try claiming after only 5m -> rejected
        s1 = await service.start_focus_session("u-focus", target_minutes=25, now=t0)
        with pytest.raises(ValueError, match="cannot be claimed yet"):
            await service.complete_focus_session("u-focus", s1.id, now=t0 + timedelta(minutes=5))

        # Claim after 21m (>= 80% of 25m = 20m) -> awarded coins + XP + streak 1
        completed1, prog1 = await service.complete_focus_session("u-focus", s1.id, now=t0 + timedelta(minutes=21))
        assert completed1.status == "completed"
        assert completed1.coins_awarded == 15
        assert completed1.xp_awarded == 50
        assert prog1.moki_coins == 15
        assert prog1.current_streak == 1
        assert prog1.completed_sessions_count == 1
        assert prog1.spin_tickets == 0

        # Starting a second session abandons nothing when previous completed; completing 3rd grants spin ticket
        s2 = await service.start_focus_session("u-focus", target_minutes=25, now=t0 + timedelta(hours=1))
        _, prog2 = await service.complete_focus_session("u-focus", s2.id, now=t0 + timedelta(hours=1, minutes=25))
        assert prog2.completed_sessions_count == 2
        assert prog2.spin_tickets == 0

        # Abandon session yields 0 rewards
        s_abort = await service.start_focus_session("u-focus", target_minutes=25, now=t0 + timedelta(hours=2))
        aborted = await service.abandon_focus_session("u-focus", s_abort.id, now=t0 + timedelta(hours=2, minutes=3))
        assert aborted.status == "abandoned"
        assert aborted.coins_awarded == 0

        # 3rd completed session awards +1 spin ticket
        s3 = await service.start_focus_session("u-focus", target_minutes=25, now=t0 + timedelta(hours=3))
        _, prog3 = await service.complete_focus_session("u-focus", s3.id, now=t0 + timedelta(hours=3, minutes=25))
        assert prog3.completed_sessions_count == 3
        assert prog3.spin_tickets == 1

        # Spin consumes ticket and rewards prize
        spin_result = await service.spin_coin_wheel("u-focus")
        assert spin_result["progression"]["spin_tickets"] == 0
        assert spin_result["value"] >= 1

        with pytest.raises(ValueError, match="No spin tickets"):
            await service.spin_coin_wheel("u-focus")

    asyncio.run(_run())


def test_task_completion_coins_idempotent_and_daily_target_claim(client: TestClient) -> None:
    headers = auth_headers("user-daily")

    # Fetch initial state
    init_resp = client.get("/progression/state", headers=headers)
    assert init_resp.status_code == 200
    assert init_resp.json()["progression"]["moki_coins"] == 0

    # Create 2 tasks and complete both -> +5 coins each, and toggling completed->completed doesn't double award
    t1 = client.post("/tasks", headers=headers, json={"title": "Review ML notes", "priority": "high"}).json()["task"]
    t2 = client.post("/tasks", headers=headers, json={"title": "Solve 5 problems", "priority": "medium"}).json()["task"]

    r1 = client.patch(f"/tasks/{t1['id']}", headers=headers, json={"status": "completed"})
    assert r1.status_code == 200
    # Re-patching completed on same task does NOT double count coins
    r1_dup = client.patch(f"/tasks/{t1['id']}", headers=headers, json={"status": "completed"})
    assert r1_dup.status_code == 200
    assert client.get("/progression/state", headers=headers).json()["progression"]["moki_coins"] == TASK_COMPLETION_COIN_REWARD

    r2 = client.patch(f"/tasks/{t2['id']}", headers=headers, json={"status": "completed"})
    assert r2.status_code == 200
    assert client.get("/progression/state", headers=headers).json()["progression"]["moki_coins"] == 2 * TASK_COMPLETION_COIN_REWARD

    # Daily target claim fails before 1 focus session completed
    claim_early = client.post("/progression/daily-target/claim", headers=headers)
    assert claim_early.status_code == 400

    # Simulate completed focus session by backdating started_at on active session in memory store
    started = client.post("/focus/start", headers=headers, json={"target_minutes": 25}).json()["session"]
    store = client.app.state.progression_store
    asyncio.run(
        store.save_focus_session(
            asyncio.run(store.get_focus_session(started["id"])).model_copy(  # type: ignore[union-attr]
                update={"started_at": datetime.now(UTC) - timedelta(minutes=30)}
            )
        )
    )
    comp = client.post(f"/focus/{started['id']}/complete", headers=headers)
    assert comp.status_code == 200

    # Now daily target (2 tasks + 1 focus session) is eligible and claimable once
    claim_ok = client.post("/progression/daily-target/claim", headers=headers)
    assert claim_ok.status_code == 200
    assert claim_ok.json()["reward_coins"] == DAILY_TARGET_REWARD_COINS

    claim_again = client.post("/progression/daily-target/claim", headers=headers)
    assert claim_again.status_code == 400


def test_shop_unlock_equip_and_sage_gating_over_api(client: TestClient) -> None:
    headers = auth_headers("user-shop")

    # Unlock fails without enough coins
    fail_buy = client.post("/progression/unlock", headers=headers, json={"item_id": "theme:diwali"})
    assert fail_buy.status_code == 400

    # Sage execution blocked (403) while locked
    sage_blocked = client.post(
        "/agents/execute",
        headers=headers,
        json={"agent": "sage", "message": "Explain gradient descent"},
    )
    assert sage_blocked.status_code == 403

    # Grant sufficient coins & 4-day streak -> Sage still blocked until 5-day streak
    store = client.app.state.progression_store
    prog = asyncio.run(store.get_or_create_progression("user-shop"))
    asyncio.run(
        store.save_progression(
            prog.model_copy(update={"moki_coins": 800, "current_streak": SAGE_REQUIRED_STREAK - 1})
        )
    )
    sage_unlock_low_streak = client.post("/progression/unlock-sage", headers=headers)
    assert sage_unlock_low_streak.status_code == 400

    # Buy Diwali theme & scholar cap -> equips automatically and deducts coins
    buy_theme = client.post("/progression/unlock", headers=headers, json={"item_id": "theme:diwali"})
    assert buy_theme.status_code == 200
    assert buy_theme.json()["progression"]["active_theme"] == "diwali"
    assert buy_theme.json()["progression"]["moki_coins"] == 680

    buy_hat = client.post("/progression/unlock", headers=headers, json={"item_id": "hat:study_cap"})
    assert buy_hat.status_code == 200
    assert buy_hat.json()["progression"]["equipped_hat"] == "hat:study_cap"

    # Unequip hat via null while switching back to classic theme
    equip_patch = client.patch(
        "/progression/equip",
        headers=headers,
        json={"active_theme": "classic", "equipped_hat": None},
    )
    assert equip_patch.status_code == 200
    assert equip_patch.json()["progression"]["active_theme"] == "classic"
    assert equip_patch.json()["progression"]["equipped_hat"] is None

    # Cannot equip unowned item
    unowned_patch = client.patch("/progression/equip", headers=headers, json={"equipped_hat": "hat:crown"})
    assert unowned_patch.status_code == 400

    # Reach 5-day streak & ensure enough coins -> unlock Sage -> /agents/execute succeeds
    prog_now = asyncio.run(store.get_or_create_progression("user-shop"))
    asyncio.run(
        store.save_progression(
            prog_now.model_copy(update={"moki_coins": SAGE_REQUIRED_COINS + 10, "current_streak": SAGE_REQUIRED_STREAK})
        )
    )
    sage_unlock = client.post("/progression/unlock-sage", headers=headers)
    assert sage_unlock.status_code == 200
    assert sage_unlock.json()["progression"]["sage_unlocked"] is True
    assert sage_unlock.json()["progression"]["moki_coins"] == 10

    # Stub Sage's AIProviderService with an offline httpx.MockTransport
    def _mock_ai(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "1. Core Intuition: Space out reviews.\n2. Recall Q1: Why spacing works?",
                        }
                    }
                ]
            },
        )

    client.app.state.sage_agent = SageAgent(
        AIProviderService(groq_api_key="test-key", transport=httpx.MockTransport(_mock_ai))
    )

    sage_run = client.post(
        "/agents/execute",
        headers=headers,
        json={"agent": "sage", "message": "Explain spaced repetition"},
    )
    assert sage_run.status_code == 200
    body = sage_run.json()
    assert body["agent"] == "sage"
    assert "Core Intuition" in body["answer"]


def _complete_onboarding(client: TestClient, headers: dict[str, str], role: str) -> None:
    assert client.post("/onboarding/answer", json={"answer": "professional"}, headers=headers).status_code == 200
    assert client.post("/onboarding/answer", json={"answer": role}, headers=headers).status_code == 200
    assert client.post("/onboarding/answer", json={"answer": "concise_professional"}, headers=headers).status_code == 200
    assert client.post("/onboarding/answer", json={"answer": "09:00-18:00"}, headers=headers).status_code == 200
    final = client.post(
        "/onboarding/answer",
        json={"answer": ["proactive_suggestions"]},
        headers=headers,
    )
    assert final.status_code == 200
    assert final.json()["profile"]["onboarding_status"] == "completed"


def test_referral_random_unowned_theme_and_all_themes_fallback(client: TestClient) -> None:
    referrer_headers = auth_headers("user-referrer")
    friend_headers = auth_headers("user-friend")
    friend2_headers = auth_headers("user-friend-2")

    ref_state = client.get("/progression/state", headers=referrer_headers).json()
    code = ref_state["progression"]["referral_code"]
    assert code.startswith("MOKI-")

    # Self-referral rejected
    self_apply = client.post("/referrals/apply", headers=referrer_headers, json={"referral_code": code})
    assert self_apply.status_code == 400

    # Friend applies referrer's code
    apply_resp = client.post("/referrals/apply", headers=friend_headers, json={"referral_code": code})
    assert apply_resp.status_code == 200
    assert apply_resp.json()["referral"]["status"] == "pending"

    # Friend completes onboarding -> auto-claims referral reward
    _complete_onboarding(client, friend_headers, "Software Engineer")

    friend_after = client.get("/progression/state", headers=friend_headers).json()["progression"]
    assert friend_after["moki_coins"] == REFERRED_FRIEND_COINS_REWARD
    assert friend_after["referral_activated"] is True

    referrer_after = client.get("/progression/state", headers=referrer_headers).json()
    unlocked_themes = [tid for tid in THEME_ITEM_IDS if tid in referrer_after["progression"]["owned_items"]]
    assert len(unlocked_themes) == 1
    assert referrer_after["progression"]["moki_coins"] == REFERRER_COINS_REWARD

    # Give referrer ALL themes, then activate a second friend -> grants +100 fallback coins + 25 coins
    store = client.app.state.progression_store
    ref_prog = asyncio.run(store.get_or_create_progression("user-referrer"))
    asyncio.run(
        store.save_progression(
            ref_prog.model_copy(update={"owned_items": list({*ref_prog.owned_items, *THEME_ITEM_IDS})})
        )
    )
    coins_before = ref_prog.moki_coins

    assert client.post("/referrals/apply", headers=friend2_headers, json={"referral_code": code}).status_code == 200
    _complete_onboarding(client, friend2_headers, "Founder")

    referrer_final = client.get("/progression/state", headers=referrer_headers).json()["progression"]
    assert referrer_final["moki_coins"] == coins_before + REFERRER_COINS_REWARD + ALL_THEMES_OWNED_FALLBACK_COINS


def test_supabase_progression_store_crud_and_secret_headers() -> None:
    tables: dict[str, dict[str, dict[str, Any]]] = {
        "user_progression": {},
        "focus_sessions": {},
        "referral_events": {},
    }
    captured_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.append(dict(request.headers))
        table = request.url.path.removeprefix("/rest/v1/")
        if table not in tables:
            return httpx.Response(404)
        store = tables[table]
        pk_field = "user_id" if table == "user_progression" else "id"

        if request.method == "GET":
            rows = list(store.values())
            for k in ("user_id", "id", "referral_code", "referrer_user_id", "referred_user_id"):
                if k in request.url.params:
                    expected = request.url.params[k].removeprefix("eq.")
                    rows = [r for r in rows if r.get(k) == expected]
            return httpx.Response(200, json=rows)

        if request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            pk = body[pk_field]
            store[pk] = dict(body)
            return httpx.Response(201, json=[store[pk]])

        return httpx.Response(405)

    async def _run() -> None:
        secret = "sb_secret_test_key_value"
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            headers={"apikey": secret, "Content-Type": "application/json"},
        )
        store = SupabaseProgressionStore(
            supabase_url="https://example.supabase.co",
            supabase_secret_key=secret,
            client=client,
        )
        prog = await store.get_or_create_progression("sb-user-1")
        assert prog.user_id == "sb-user-1"
        assert prog.referral_code.startswith("MOKI-")

        found = await store.find_user_by_referral_code(prog.referral_code)
        assert found is not None and found.user_id == "sb-user-1"

        # Non-JWT secret key should not inject Bearer header by default
        default_store = SupabaseProgressionStore(
            supabase_url="https://example.supabase.co",
            supabase_secret_key="sb_secret_opaque_key",
        )
        assert "authorization" not in {k.lower() for k in default_store._client.headers}
        assert default_store._client.headers["apikey"] == "sb_secret_opaque_key"
        await default_store.aclose()
        await client.aclose()

    asyncio.run(_run())
