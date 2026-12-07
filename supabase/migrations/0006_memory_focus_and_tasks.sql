-- MOKI Migration 0006: Task history/review protection, 4-category Memory Centre, and Focus reward ledger.

alter table public.workspace_tasks
    add column if not exists updated_at timestamptz null,
    add column if not exists manual_edited boolean not null default false,
    add column if not exists change_history jsonb not null default '[]'::jsonb,
    add column if not exists source_fingerprint text null,
    add column if not exists source_notice_id text null,
    add column if not exists needs_review_reason text null;

alter table public.workspace_memories
    add column if not exists memory_category text not null default 'profile'
        check (memory_category in ('profile', 'knowledge', 'experience', 'conversation')),
    add column if not exists title text null,
    add column if not exists source_type text not null default 'user_explicit'
        check (source_type in ('user_explicit', 'uploaded_doc', 'task_outcome', 'conversation_summary', 'ai_inferred')),
    add column if not exists source_label text null,
    add column if not exists confidence text not null default 'confirmed'
        check (confidence in ('confirmed', 'inferred')),
    add column if not exists agent_access jsonb not null default '["moki","scout","sunny","pip","echo","sage"]'::jsonb,
    add column if not exists updated_at timestamptz null;

create table if not exists public.reward_ledger (
    id text primary key,
    user_id text not null,
    event_type text not null,
    coins_delta integer not null default 0,
    xp_delta integer not null default 0,
    shields_delta integer not null default 0,
    description text not null,
    idempotency_key text not null unique,
    created_at timestamptz not null default now()
);

create index if not exists idx_reward_ledger_user_created
    on public.reward_ledger (user_id, created_at desc);

alter table public.reward_ledger enable row level security;

drop policy if exists reward_ledger_owner_all on public.reward_ledger;
create policy reward_ledger_owner_all
    on public.reward_ledger
    for select
    using (auth.uid()::text = user_id);

grant select, insert, update, delete on table public.reward_ledger to service_role;
