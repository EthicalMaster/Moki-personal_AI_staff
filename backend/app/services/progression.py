"""Domain logic for Focus Arena, Moki Coins, Streaks, Wardrobe/Theme unlocks, Sage, and Referrals."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
import asyncio
import random
from typing import Any
from uuid import uuid4

from app.services.notifications import NotificationService
from app.storage.interfaces import (
    FocusSessionRecord,
    ProfileStore,
    ProgressionStore,
    ReferralEventRecord,
    TaskRepository,
    UserProgressionRecord,
)

SAGE_REQUIRED_COINS = 500
SAGE_REQUIRED_STREAK = 5
DAILY_TARGET_REWARD_COINS = 35
TASK_COMPLETION_COIN_REWARD = 5
REFERRER_COINS_REWARD = 25
REFERRED_FRIEND_COINS_REWARD = 50
ALL_THEMES_OWNED_FALLBACK_COINS = 100


@dataclass(frozen=True)
class CatalogItem:
    id: str
    kind: str  # 'theme' | 'hat' | 'outfit' | 'accessory'
    name: str
    description: str
    price: int
    preview_color: str


CATALOG_ITEMS: tuple[CatalogItem, ...] = (
    # Launch Themes
    CatalogItem("theme:classic", "theme", "Warm Ivory", "Moki's calm cream & plum signature theme.", 0, "#FFF9F2"),
    CatalogItem("theme:winter", "theme", "Winter Frost", "Crisp pine green, snowy cream, and cranberry warmth.", 120, "#E7F4EE"),
    CatalogItem("theme:diwali", "theme", "Diwali Golden Glow", "Warm marigold amber, diya gold, and twilight plum.", 120, "#FFF2D6"),
    CatalogItem("theme:newyear", "theme", "New Year Midnight", "Champagne gold accents on deep starry lavender.", 140, "#EDE8FF"),
    CatalogItem("theme:sakura", "theme", "Sakura Spring", "Soft cherry blossom pink paired with calm sage.", 100, "#FCEBF2"),
    CatalogItem("theme:matcha", "theme", "Matcha Focus", "Botanical matcha green with warm stone paper tones.", 100, "#EAF5EC"),
    # Moki Wardrobe (hats, outfits, accessories)
    CatalogItem("hat:study_cap", "hat", "Scholar Cap", "A cosy navy cap for deep study sessions.", 45, "#3E4C7A"),
    CatalogItem("hat:santa", "hat", "Winter Pom Hat", "Festive knitted winter hat with fluffy trim.", 80, "#C94A4A"),
    CatalogItem("hat:crown", "hat", "Golden Focus Crown", "Earned prestige crown for streak legends.", 160, "#F6C945"),
    CatalogItem("outfit:cozy_scarf", "outfit", "Plum Knit Scarf", "Snuggly winter scarf around Moki's shoulders.", 55, "#7A5BA6"),
    CatalogItem("outfit:hoodie", "outfit", "Sage Study Hoodie", "Soft sage collar trim built for long sprints.", 90, "#75B994"),
    CatalogItem("acc:glasses", "accessory", "Round Study Specs", "Minimalist tortoiseshell-plum frames.", 40, "#4A3A5C"),
    CatalogItem("acc:headphones", "accessory", "Lo-Fi Headphones", "Mint studio headphones to tune out distractions.", 75, "#9FD8BB"),
    CatalogItem("acc:diya_pin", "accessory", "Golden Diya Pin", "Warm glowing festival charm beside Moki's notepad.", 65, "#F5B841"),
)

CATALOG_MAP: dict[str, CatalogItem] = {item.id: item for item in CATALOG_ITEMS}
THEME_ITEM_IDS: tuple[str, ...] = tuple(item.id for item in CATALOG_ITEMS if item.kind == "theme" and item.price > 0)

SPIN_PRIZES: tuple[tuple[str, int, str, int], ...] = (
    # (prize_id, weight, label, value)
    ("coins_20", 35, "+20 Moki Coins", 20),
    ("coins_35", 30, "+35 Moki Coins", 35),
    ("coins_50", 20, "+50 Moki Coins", 50),
    ("shield_1", 10, "+1 Streak Shield", 1),
    ("coins_100", 5, "Jackpot! +100 Moki Coins", 100),
)


class ProgressionService:
    """Coordinates Focus sessions, coins, streaks, spins, shop unlocks, Sage, and referrals."""

    def __init__(
        self,
        *,
        store: ProgressionStore,
        task_repository: TaskRepository | None = None,
        profile_store: ProfileStore | None = None,
        notification_service: NotificationService | None = None,
        min_completion_ratio: float = 0.8,
        rng: random.Random | None = None,
    ) -> None:
        self._store = store
        self._tasks = task_repository
        self._profiles = profile_store
        self._notifications = notification_service
        self._min_ratio = max(0.0, min(min_completion_ratio, 1.0))
        self._rng = rng or random.Random()
        self._user_locks: dict[str, asyncio.Lock] = {}
        self._ledger: dict[str, list[dict[str, Any]]] = {}
        self._ledger_keys: set[str] = set()
        self._claimed_weekly: dict[str, set[str]] = {}
        self._completed_task_keys: set[tuple[str, str]] = set()

    def _user_lock(self, user_id: str) -> asyncio.Lock:
        lock = self._user_locks.get(user_id)
        if lock is None:
            lock = asyncio.Lock()
            self._user_locks[user_id] = lock
        return lock

    def _record_ledger(
        self,
        *,
        user_id: str,
        event_type: str,
        coins_delta: int = 0,
        xp_delta: int = 0,
        shields_delta: int = 0,
        description: str,
        idempotency_key: str,
    ) -> bool:
        if idempotency_key in self._ledger_keys:
            return False
        self._ledger_keys.add(idempotency_key)
        entry = {
            "id": f"led-{uuid4().hex[:10]}",
            "event_type": event_type,
            "coins_delta": coins_delta,
            "xp_delta": xp_delta,
            "shields_delta": shields_delta,
            "description": description,
            "created_at": datetime.now(UTC).isoformat(),
        }
        items = self._ledger.setdefault(user_id, [])
        items.insert(0, entry)
        if len(items) > 40:
            del items[40:]
        return True

    @staticmethod
    def _week_key(ref_date: date) -> str:
        iso_year, iso_week, _ = ref_date.isocalendar()
        return f"{iso_year}-W{iso_week:02d}"

    @staticmethod
    def _compute_milestones(prog: UserProgressionRecord) -> list[dict[str, Any]]:
        return [
            {
                "id": "first_focus",
                "title": "First Focus Sprint",
                "target": 1,
                "progress": min(1, prog.completed_sessions_count),
                "unlocked": prog.completed_sessions_count >= 1,
            },
            {
                "id": "streak_3",
                "title": "3-Day Momentum",
                "target": 3,
                "progress": min(3, prog.longest_streak),
                "unlocked": prog.longest_streak >= 3,
            },
            {
                "id": "deep_10",
                "title": "Deep Work Veteran",
                "target": 10,
                "progress": min(10, prog.completed_sessions_count),
                "unlocked": prog.completed_sessions_count >= 10,
            },
            {
                "id": "xp_300",
                "title": "Focus Scholar (300 XP)",
                "target": 300,
                "progress": min(300, prog.xp),
                "unlocked": prog.xp >= 300,
            },
            {
                "id": "sage_unlocked",
                "title": "Sage Apprentice",
                "target": 1,
                "progress": 1 if prog.sage_unlocked else 0,
                "unlocked": prog.sage_unlocked,
            },
        ]

    async def _notify(
        self,
        *,
        user_id: str,
        title: str,
        message: str,
        dedupe_key: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if self._notifications is None:
            return
        await self._notifications.notify(
            user_id=user_id,
            notif_type="system",
            title=title,
            message=message,
            dedupe_key=dedupe_key,
            metadata=metadata or {},
        )

    def _apply_streak_activity(
        self,
        prog: UserProgressionRecord,
        today: date,
    ) -> UserProgressionRecord:
        today_str = today.isoformat()
        if prog.last_active_date == today_str:
            return prog

        new_streak = 1
        shields_used = 0
        if prog.last_active_date:
            try:
                last_day = date.fromisoformat(prog.last_active_date)
                delta = (today - last_day).days
                if delta == 1:
                    new_streak = prog.current_streak + 1
                elif delta == 2 and prog.streak_shields > 0:
                    new_streak = prog.current_streak + 1
                    shields_used = 1
                elif delta <= 0:
                    new_streak = max(1, prog.current_streak)
            except ValueError:
                new_streak = 1

        bonus_ticket = 1 if new_streak >= 3 and new_streak % 3 == 0 else 0
        return prog.model_copy(
            update={
                "current_streak": new_streak,
                "longest_streak": max(prog.longest_streak, new_streak),
                "streak_shields": max(0, prog.streak_shields - shields_used),
                "last_active_date": today_str,
                "spin_tickets": prog.spin_tickets + bonus_ticket,
            }
        )

    async def get_full_state(self, user_id: str, *, now: datetime | None = None) -> dict[str, Any]:
        ref_now = now or datetime.now(UTC)
        today_str = ref_now.date().isoformat()
        prog = await self._store.get_or_create_progression(user_id)
        sessions = await self._store.list_focus_sessions(user_id, limit=25)
        active = next((s for s in sessions if s.status == "active"), None)
        referrals = await self._store.list_referrals_for_referrer(user_id)
        incoming_referral = await self._store.get_referral_by_referred_user(user_id)

        tasks_completed_today = 0
        if self._tasks is not None:
            tasks = await self._tasks.list_for_user(user_id)
            for t in tasks:
                comp = t.get("completed_at")
                if t.get("status") == "completed" and isinstance(comp, str) and comp[:10] == today_str:
                    tasks_completed_today += 1

        sessions_completed_today = sum(
            1
            for s in sessions
            if s.status == "completed" and s.ended_at is not None and s.ended_at.date().isoformat() == today_str
        )

        week_start_dt = ref_now - timedelta(days=ref_now.weekday())
        week_start_day = week_start_dt.date()
        week_key = self._week_key(ref_now.date())
        sessions_this_week = [
            s
            for s in sessions
            if s.status == "completed" and s.ended_at is not None and s.ended_at.date() >= week_start_day
        ]
        minutes_this_week = sum(s.elapsed_minutes for s in sessions_this_week)
        weekly_claimed = week_key in self._claimed_weekly.get(user_id, set())
        weekly_target_minutes = 120
        weekly_target_sessions = 4

        return {
            "progression": prog.model_dump(mode="json"),
            "active_session": active.model_dump(mode="json") if active else None,
            "recent_sessions": [s.model_dump(mode="json") for s in sessions],
            "catalog": [
                {
                    "id": item.id,
                    "kind": item.kind,
                    "name": item.name,
                    "description": item.description,
                    "price": item.price,
                    "preview_color": item.preview_color,
                    "owned": item.id in prog.owned_items,
                }
                for item in CATALOG_ITEMS
            ],
            "sage_requirement": {
                "coins": SAGE_REQUIRED_COINS,
                "streak": SAGE_REQUIRED_STREAK,
                "eligible": (
                    not prog.sage_unlocked
                    and prog.moki_coins >= SAGE_REQUIRED_COINS
                    and prog.current_streak >= SAGE_REQUIRED_STREAK
                ),
            },
            "today_progress": {
                "date": today_str,
                "tasks_completed_today": tasks_completed_today,
                "sessions_completed_today": sessions_completed_today,
                "target_tasks": prog.daily_target_tasks,
                "target_sessions": prog.daily_target_sessions,
                "claimed_today": prog.daily_target_claimed_date == today_str,
                "eligible_to_claim": (
                    prog.daily_target_claimed_date != today_str
                    and tasks_completed_today >= prog.daily_target_tasks
                    and sessions_completed_today >= prog.daily_target_sessions
                ),
            },
            "weekly_challenge": {
                "week_key": week_key,
                "sessions_completed": len(sessions_this_week),
                "target_sessions": weekly_target_sessions,
                "minutes_focused": minutes_this_week,
                "target_minutes": weekly_target_minutes,
                "coins_reward": 60,
                "xp_reward": 80,
                "claimed_this_week": weekly_claimed,
                "eligible_to_claim": (
                    not weekly_claimed
                    and (len(sessions_this_week) >= weekly_target_sessions or minutes_this_week >= weekly_target_minutes)
                ),
            },
            "milestones": self._compute_milestones(prog),
            "reward_history": list(self._ledger.get(user_id, [])[:20]),
            "referrals": [r.model_dump(mode="json") for r in referrals],
            "incoming_referral": incoming_referral.model_dump(mode="json") if incoming_referral else None,
        }

    async def start_focus_session(
        self,
        user_id: str,
        *,
        target_minutes: int,
        task_id: str | None = None,
        task_title: str | None = None,
        now: datetime | None = None,
    ) -> FocusSessionRecord:
        if target_minutes < 5 or target_minutes > 180:
            raise ValueError("Focus duration must be between 5 and 180 minutes.")

        ref_now = now or datetime.now(UTC)
        sessions = await self._store.list_focus_sessions(user_id, limit=10)
        for existing in sessions:
            if existing.status == "active":
                elapsed = max(0, int((ref_now - existing.started_at).total_seconds() // 60))
                await self._store.save_focus_session(
                    existing.model_copy(
                        update={
                            "status": "abandoned",
                            "elapsed_minutes": elapsed,
                            "ended_at": ref_now,
                        }
                    )
                )

        session = FocusSessionRecord(
            id=f"focus-{uuid4().hex[:10]}",
            user_id=user_id,
            task_id=task_id,
            task_title=task_title,
            target_minutes=target_minutes,
            elapsed_minutes=0,
            status="active",
            started_at=ref_now,
        )
        return await self._store.save_focus_session(session)

    async def complete_focus_session(
        self,
        user_id: str,
        session_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[FocusSessionRecord, UserProgressionRecord]:
        async with self._user_lock(user_id):
            session = await self._store.get_focus_session(session_id)
            if session is None or session.user_id != user_id:
                raise ValueError("Focus session was not found.")
            if session.status != "active":
                raise ValueError(f"Focus session is already {session.status}.")

            ref_now = now or datetime.now(UTC)
            elapsed_seconds = max(0.0, (ref_now - session.started_at).total_seconds())
            min_required_seconds = session.target_minutes * 60.0 * self._min_ratio
            if elapsed_seconds < min_required_seconds:
                remaining_min = max(1, int((min_required_seconds - elapsed_seconds + 59) // 60))
                raise ValueError(
                    f"Focus session cannot be claimed yet — stay focused for about {remaining_min} more minute(s) or end early without rewards."
                )

            elapsed_minutes = max(session.target_minutes, int(round(elapsed_seconds / 60.0)))
            coins = max(10, int(round(session.target_minutes * 0.6)))
            xp = session.target_minutes * 2

            updated_session = await self._store.save_focus_session(
                session.model_copy(
                    update={
                        "status": "completed",
                        "elapsed_minutes": elapsed_minutes,
                        "coins_awarded": coins,
                        "xp_awarded": xp,
                        "ended_at": ref_now,
                    }
                )
            )

            prog = await self._store.get_or_create_progression(user_id)
            new_count = prog.completed_sessions_count + 1
            milestone_spin = 1 if new_count % 3 == 0 else 0
            prog = self._apply_streak_activity(prog, ref_now.date())
            prog = prog.model_copy(
                update={
                    "moki_coins": prog.moki_coins + coins,
                    "xp": prog.xp + xp,
                    "total_focus_minutes": prog.total_focus_minutes + elapsed_minutes,
                    "completed_sessions_count": new_count,
                    "spin_tickets": prog.spin_tickets + milestone_spin,
                }
            )
            saved_prog = await self._store.save_progression(prog)
            self._record_ledger(
                user_id=user_id,
                event_type="focus_completed",
                coins_delta=coins,
                xp_delta=xp,
                description=f"Completed {session.target_minutes}m focus session",
                idempotency_key=f"focus:{session.id}",
            )

        if self._tasks is not None and hasattr(self._tasks, "add_activity_for_user"):
            await self._tasks.add_activity_for_user(
                user_id,
                agent="planner",
                text=f"Completed {session.target_minutes}m focus session (+{coins} Moki Coins, +{xp} XP)",
            )

        await self._notify(
            user_id=user_id,
            title="Focus session complete",
            message=(
                f"Earned +{coins} Moki Coins and +{xp} XP"
                + (" plus +1 Milestone Spin Ticket!" if milestone_spin else ".")
            ),
            dedupe_key=f"focus_complete:{session.id}",
        )

        # Activate incoming referral automatically once user proves genuine activity
        await self._try_activate_referral_for_user(user_id)

        return updated_session, saved_prog

    async def abandon_focus_session(
        self,
        user_id: str,
        session_id: str,
        *,
        now: datetime | None = None,
    ) -> FocusSessionRecord:
        session = await self._store.get_focus_session(session_id)
        if session is None or session.user_id != user_id:
            raise ValueError("Focus session was not found.")
        if session.status != "active":
            raise ValueError(f"Focus session is already {session.status}.")

        ref_now = now or datetime.now(UTC)
        elapsed_minutes = max(0, int((ref_now - session.started_at).total_seconds() // 60))
        updated = await self._store.save_focus_session(
            session.model_copy(
                update={
                    "status": "abandoned",
                    "elapsed_minutes": elapsed_minutes,
                    "coins_awarded": 0,
                    "xp_awarded": 0,
                    "ended_at": ref_now,
                }
            )
        )
        return updated

    async def record_task_completed(self, user_id: str, task_title: str) -> UserProgressionRecord:
        prog = await self._store.get_or_create_progression(user_id)
        prog = self._apply_streak_activity(prog, datetime.now(UTC).date())
        prog = prog.model_copy(
            update={
                "moki_coins": prog.moki_coins + TASK_COMPLETION_COIN_REWARD,
                "xp": prog.xp + 10,
            }
        )
        saved = await self._store.save_progression(prog)
        await self._try_activate_referral_for_user(user_id)
        return saved

    async def claim_daily_target(
        self,
        user_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[UserProgressionRecord, int]:
        async with self._user_lock(user_id):
            ref_now = now or datetime.now(UTC)
            state = await self.get_full_state(user_id, now=ref_now)
            today = state["today_progress"]
            if today["claimed_today"]:
                raise ValueError("Today's daily target reward has already been claimed.")
            if not today["eligible_to_claim"]:
                raise ValueError(
                    f"Complete {today['target_tasks']} tasks ({today['tasks_completed_today']}/{today['target_tasks']}) "
                    f"and {today['target_sessions']} focus session ({today['sessions_completed_today']}/{today['target_sessions']}) today to claim."
                )

            prog = await self._store.get_or_create_progression(user_id)
            prog = self._apply_streak_activity(prog, ref_now.date())
            prog = prog.model_copy(
                update={
                    "moki_coins": prog.moki_coins + DAILY_TARGET_REWARD_COINS,
                    "xp": prog.xp + 40,
                    "daily_target_claimed_date": today["date"],
                }
            )
            saved = await self._store.save_progression(prog)
            self._record_ledger(
                user_id=user_id,
                event_type="daily_target_claimed",
                coins_delta=DAILY_TARGET_REWARD_COINS,
                xp_delta=40,
                description=f"Daily target reward ({today['date']})",
                idempotency_key=f"daily_target:{user_id}:{today['date']}",
            )
            await self._notify(
                user_id=user_id,
                title="Daily Target Cleared",
                message=f"Claimed +{DAILY_TARGET_REWARD_COINS} Moki Coins! Streak: {saved.current_streak} day(s).",
                dedupe_key=f"daily_target:{user_id}:{today['date']}",
            )
            return saved, DAILY_TARGET_REWARD_COINS

    async def claim_weekly_challenge(
        self,
        user_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[UserProgressionRecord, int]:
        async with self._user_lock(user_id):
            ref_now = now or datetime.now(UTC)
            state = await self.get_full_state(user_id, now=ref_now)
            weekly = state["weekly_challenge"]
            if weekly["claimed_this_week"]:
                raise ValueError("This week's challenge reward has already been claimed.")
            if not weekly["eligible_to_claim"]:
                raise ValueError(
                    f"Complete {weekly['target_sessions']} focus sessions or {weekly['target_minutes']} focus minutes this week to claim."
                )
            coins_reward = int(weekly["coins_reward"])
            xp_reward = int(weekly["xp_reward"])
            prog = await self._store.get_or_create_progression(user_id)
            prog = prog.model_copy(
                update={
                    "moki_coins": prog.moki_coins + coins_reward,
                    "xp": prog.xp + xp_reward,
                }
            )
            saved = await self._store.save_progression(prog)
            self._claimed_weekly.setdefault(user_id, set()).add(weekly["week_key"])
            self._record_ledger(
                user_id=user_id,
                event_type="weekly_challenge_claimed",
                coins_delta=coins_reward,
                xp_delta=xp_reward,
                description=f"Weekly focus challenge ({weekly['week_key']})",
                idempotency_key=f"weekly:{user_id}:{weekly['week_key']}",
            )
            await self._notify(
                user_id=user_id,
                title="Weekly Focus Challenge Complete",
                message=f"Claimed +{coins_reward} Moki Coins and +{xp_reward} XP for {weekly['week_key']}!",
                dedupe_key=f"weekly_challenge:{user_id}:{weekly['week_key']}",
            )
            return saved, coins_reward

    async def spin_coin_wheel(self, user_id: str) -> dict[str, Any]:
        async with self._user_lock(user_id):
            prog = await self._store.get_or_create_progression(user_id)
            if prog.spin_tickets < 1:
                raise ValueError("No spin tickets available yet. Complete 3 focus sessions or hit a 3-day streak milestone.")

            weights = [p[1] for p in SPIN_PRIZES]
            chosen = self._rng.choices(SPIN_PRIZES, weights=weights, k=1)[0]
            prize_id, _, label, value = chosen

            updates: dict[str, Any] = {"spin_tickets": prog.spin_tickets - 1}
            if prize_id == "shield_1":
                updates["streak_shields"] = prog.streak_shields + value
            else:
                updates["moki_coins"] = prog.moki_coins + value

            saved = await self._store.save_progression(prog.model_copy(update=updates))
            self._record_ledger(
                user_id=user_id,
                event_type="coin_spin",
                coins_delta=0 if prize_id == "shield_1" else value,
                shields_delta=value if prize_id == "shield_1" else 0,
                description=f"Coin spin: {label}",
                idempotency_key=f"spin:{user_id}:{uuid4().hex[:10]}",
            )
            await self._notify(
                user_id=user_id,
                title="Milestone Spin Reward",
                message=f"You spun: {label}!",
            )
            return {
                "prize_id": prize_id,
                "label": label,
                "value": value,
                "progression": saved.model_dump(mode="json"),
            }

    async def unlock_catalog_item(self, user_id: str, item_id: str) -> UserProgressionRecord:
        async with self._user_lock(user_id):
            item = CATALOG_MAP.get(item_id)
            if item is None:
                raise ValueError(f"Unknown catalog item '{item_id}'.")

            prog = await self._store.get_or_create_progression(user_id)
            if item_id in prog.owned_items:
                return prog

            if prog.moki_coins < item.price:
                raise ValueError(f"Need {item.price} Moki Coins to unlock {item.name} (you have {prog.moki_coins}).")

            new_owned = [*prog.owned_items, item_id]
            updates: dict[str, Any] = {
                "moki_coins": prog.moki_coins - item.price,
                "owned_items": new_owned,
            }
            if item.kind == "theme":
                updates["active_theme"] = item_id.removeprefix("theme:")
            elif item.kind == "hat":
                updates["equipped_hat"] = item_id
            elif item.kind == "outfit":
                updates["equipped_outfit"] = item_id
            elif item.kind == "accessory":
                updates["equipped_accessory"] = item_id

            saved = await self._store.save_progression(prog.model_copy(update=updates))
            self._record_ledger(
                user_id=user_id,
                event_type="catalog_unlock",
                coins_delta=-item.price,
                description=f"Unlocked {item.name}",
                idempotency_key=f"unlock:{user_id}:{item_id}",
            )
            await self._notify(
                user_id=user_id,
                title="Unlocked in Moki Studio",
                message=f"Unlocked & equipped {item.name}!",
                dedupe_key=f"unlock:{user_id}:{item_id}",
            )
            return saved

    async def equip_cosmetics(
        self,
        user_id: str,
        *,
        active_theme: str | None = None,
        equipped_hat: str | None = ...,  # type: ignore[assignment]
        equipped_outfit: str | None = ...,  # type: ignore[assignment]
        equipped_accessory: str | None = ...,  # type: ignore[assignment]
    ) -> UserProgressionRecord:
        prog = await self._store.get_or_create_progression(user_id)
        owned = set(prog.owned_items)
        updates: dict[str, Any] = {}

        if active_theme is not None:
            theme_key = active_theme if active_theme.startswith("theme:") else f"theme:{active_theme}"
            if theme_key not in owned:
                raise ValueError(f"Theme '{active_theme}' is not unlocked yet.")
            updates["active_theme"] = theme_key.removeprefix("theme:")

        for field_name, val, expected_kind in (
            ("equipped_hat", equipped_hat, "hat"),
            ("equipped_outfit", equipped_outfit, "outfit"),
            ("equipped_accessory", equipped_accessory, "accessory"),
        ):
            if val is ...:
                continue
            if val is None or val == "":
                updates[field_name] = None
            else:
                meta = CATALOG_MAP.get(val)
                if meta is None or meta.kind != expected_kind or val not in owned:
                    raise ValueError(f"Cosmetic '{val}' is not unlocked.")
                updates[field_name] = val

        return await self._store.save_progression(prog.model_copy(update=updates))

    async def unlock_sage(self, user_id: str) -> UserProgressionRecord:
        prog = await self._store.get_or_create_progression(user_id)
        if prog.sage_unlocked:
            return prog
        if prog.current_streak < SAGE_REQUIRED_STREAK:
            raise ValueError(
                f"Sage requires a {SAGE_REQUIRED_STREAK}-day streak (current: {prog.current_streak} days)."
            )
        if prog.moki_coins < SAGE_REQUIRED_COINS:
            raise ValueError(
                f"Sage requires {SAGE_REQUIRED_COINS} Moki Coins (you have {prog.moki_coins})."
            )

        saved = await self._store.save_progression(
            prog.model_copy(
                update={
                    "sage_unlocked": True,
                    "moki_coins": prog.moki_coins - SAGE_REQUIRED_COINS,
                }
            )
        )
        await self._notify(
            user_id=user_id,
            title="Secret Agent Unlocked: Sage",
            message="You unlocked Sage, your dedicated study & deep-learning specialist!",
            dedupe_key=f"sage_unlock:{user_id}",
        )
        return saved

    async def apply_referral_code(self, user_id: str, code: str) -> ReferralEventRecord:
        cleaned = code.strip().upper()
        if not cleaned:
            raise ValueError("Referral code is required.")

        prog = await self._store.get_or_create_progression(user_id)
        if prog.referred_by_code:
            raise ValueError("You have already applied a referral code.")

        referrer = await self._store.find_user_by_referral_code(cleaned)
        if referrer is None:
            raise ValueError("Referral code was not found.")
        if referrer.user_id == user_id:
            raise ValueError("You cannot apply your own referral code.")

        existing = await self._store.get_referral_by_referred_user(user_id)
        if existing is not None:
            return existing

        event = ReferralEventRecord(
            id=f"ref-{uuid4().hex[:10]}",
            referrer_user_id=referrer.user_id,
            referred_user_id=user_id,
            referral_code=cleaned,
            referrer_coins=REFERRER_COINS_REWARD,
            referred_coins=REFERRED_FRIEND_COINS_REWARD,
            status="pending",
            created_at=datetime.now(UTC),
        )
        await self._store.save_referral_event(event)
        await self._store.save_progression(prog.model_copy(update={"referred_by_code": cleaned}))
        return event

    async def _try_activate_referral_for_user(self, user_id: str) -> ReferralEventRecord | None:
        event = await self._store.get_referral_by_referred_user(user_id)
        if event is None or event.status == "claimed":
            return event

        referred_prog = await self._store.get_or_create_progression(user_id)
        onboarding_done = False
        if self._profiles is not None:
            prof = await self._profiles.get_profile(user_id)
            if prof is not None and prof.onboarding_status == "completed":
                onboarding_done = True

        has_activity = referred_prog.completed_sessions_count >= 1 or referred_prog.xp >= 10
        if not (onboarding_done or has_activity):
            return None

        # Grant friend starter bonus
        await self._store.save_progression(
            referred_prog.model_copy(
                update={
                    "moki_coins": referred_prog.moki_coins + REFERRED_FRIEND_COINS_REWARD,
                    "referral_activated": True,
                }
            )
        )

        # Grant referrer 1 random unowned theme + 25 coins (fallback +100 coins if all owned)
        referrer_prog = await self._store.get_or_create_progression(event.referrer_user_id)
        unowned_themes = [tid for tid in THEME_ITEM_IDS if tid not in referrer_prog.owned_items]
        reward_theme_id: str | None = None
        new_owned = list(referrer_prog.owned_items)
        coin_bonus = REFERRER_COINS_REWARD

        if unowned_themes:
            reward_theme_id = self._rng.choice(unowned_themes)
            new_owned.append(reward_theme_id)
        else:
            coin_bonus += ALL_THEMES_OWNED_FALLBACK_COINS

        await self._store.save_progression(
            referrer_prog.model_copy(
                update={
                    "moki_coins": referrer_prog.moki_coins + coin_bonus,
                    "owned_items": new_owned,
                }
            )
        )

        claimed = await self._store.save_referral_event(
            event.model_copy(
                update={
                    "status": "claimed",
                    "reward_theme_id": reward_theme_id,
                    "referrer_coins": coin_bonus,
                    "claimed_at": datetime.now(UTC),
                }
            )
        )

        if reward_theme_id and reward_theme_id in CATALOG_MAP:
            theme_name = CATALOG_MAP[reward_theme_id].name
            msg = f"Your friend activated their workspace! Unlocked free Mystery Theme '{theme_name}' + {coin_bonus} Moki Coins."
        else:
            msg = f"Your friend activated their workspace! Awarded +{coin_bonus} Moki Coins."

        await self._notify(
            user_id=event.referrer_user_id,
            title="Referral Reward Unlocked!",
            message=msg,
            dedupe_key=f"referral_claimed:{claimed.id}",
        )
        await self._notify(
            user_id=user_id,
            title="Invite Welcome Bonus!",
            message=f"Added +{REFERRED_FRIEND_COINS_REWARD} starter Moki Coins to your balance.",
            dedupe_key=f"referral_welcome:{claimed.id}",
        )
        return claimed

    async def claim_referral_reward(self, user_id: str) -> ReferralEventRecord | None:
        return await self._try_activate_referral_for_user(user_id)
