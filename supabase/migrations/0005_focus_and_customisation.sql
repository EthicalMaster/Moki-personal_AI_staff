-- MOKI Track B migration: Focus Arena, Moki Coins, Streaks, Wardrobe/Theme unlocks, Sage secret agent, and Referrals.

create table if not exists public.user_progression (
    user_id text primary key,
    moki_coins integer not null default 0 check (moki_coins >= 0),
    xp integer not null default 0 check (xp >= 0),
    current_streak integer not null default 0 check (current_streak >= 0),
    longest_streak integer not null default 0 check (longest_streak >= 0),
    streak_shields integer not null default 0 check (streak_shields >= 0),
    last_active_date text null,
    spin_tickets integer not null default 0 check (spin_tickets >= 0),
    total_focus_minutes integer not null default 0 check (total_focus_minutes >= 0),
    completed_sessions_count integer not null default 0 check (completed_sessions_count >= 0),
    sage_unlocked boolean not null default false,
    active_theme text not null default 'classic',
    equipped_hat text null,
    equipped_outfit text null,
    equipped_accessory text null,
    owned_items jsonb not null default '["theme:classic"]'::jsonb,
    referral_code text not null unique,
    referred_by_code text null,
    referral_activated boolean not null default false,
    daily_target_sessions integer not null default 1 check (daily_target_sessions >= 1),
    daily_target_tasks integer not null default 2 check (daily_target_tasks >= 1),
    daily_target_claimed_date text null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists public.focus_sessions (
    id text primary key,
    user_id text not null,
    task_id text null,
    task_title text null,
    target_minutes integer not null check (target_minutes >= 5 and target_minutes <= 180),
    elapsed_minutes integer not null default 0 check (elapsed_minutes >= 0),
    status text not null default 'active' check (status in ('active', 'completed', 'abandoned')),
    coins_awarded integer not null default 0,
    xp_awarded integer not null default 0,
    started_at timestamptz not null default now(),
    ended_at timestamptz null
);

create index if not exists idx_focus_sessions_user_started
    on public.focus_sessions (user_id, started_at desc);

create table if not exists public.referral_events (
    id text primary key,
    referrer_user_id text not null,
    referred_user_id text not null unique,
    referral_code text not null,
    reward_theme_id text null,
    referrer_coins integer not null default 25,
    referred_coins integer not null default 50,
    status text not null default 'pending' check (status in ('pending', 'claimed')),
    created_at timestamptz not null default now(),
    claimed_at timestamptz null
);

create index if not exists idx_referral_events_referrer
    on public.referral_events (referrer_user_id, created_at desc);

alter table public.user_progression enable row level security;
alter table public.focus_sessions enable row level security;
alter table public.referral_events enable row level security;

drop policy if exists user_progression_owner_all on public.user_progression;
create policy user_progression_owner_all
    on public.user_progression
    for all
    using (auth.uid()::text = user_id)
    with check (auth.uid()::text = user_id);

drop policy if exists focus_sessions_owner_all on public.focus_sessions;
create policy focus_sessions_owner_all
    on public.focus_sessions
    for all
    using (auth.uid()::text = user_id)
    with check (auth.uid()::text = user_id);

drop policy if exists referral_events_owner_select on public.referral_events;
create policy referral_events_owner_select
    on public.referral_events
    for select
    using (auth.uid()::text = referrer_user_id or auth.uid()::text = referred_user_id);

grant select, insert, update, delete on table public.user_progression to service_role;
grant select, insert, update, delete on table public.focus_sessions to service_role;
grant select, insert, update, delete on table public.referral_events to service_role;
