-- MOKI Phase B/C migration: persistent user profiles, adaptive onboarding state, and agent preferences.

create table if not exists public.user_profiles (
    user_id text primary key,
    display_name text null,
    primary_focus text null check (
        primary_focus is null or primary_focus in ('studies', 'professional', 'personal', 'multiple')
    ),
    role_or_context text null,
    onboarding_status text not null default 'not_started' check (
        onboarding_status in ('not_started', 'in_progress', 'completed', 'skipped')
    ),
    onboarding_state jsonb not null default '{}'::jsonb,
    agent_preferences jsonb not null default '{}'::jsonb,
    integration_permissions jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    completed_at timestamptz null
);

create index if not exists idx_user_profiles_onboarding_status
    on public.user_profiles (onboarding_status);

alter table public.user_profiles enable row level security;

drop policy if exists user_profiles_owner_select on public.user_profiles;
create policy user_profiles_owner_select
    on public.user_profiles
    for select
    using (auth.uid()::text = user_id);

drop policy if exists user_profiles_owner_insert on public.user_profiles;
create policy user_profiles_owner_insert
    on public.user_profiles
    for insert
    with check (auth.uid()::text = user_id);

drop policy if exists user_profiles_owner_update on public.user_profiles;
create policy user_profiles_owner_update
    on public.user_profiles
    for update
    using (auth.uid()::text = user_id)
    with check (auth.uid()::text = user_id);

grant select, insert, update, delete
on table public.user_profiles
to service_role;
