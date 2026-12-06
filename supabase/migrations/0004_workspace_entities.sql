-- MOKI Track A migration: persistent workspace entities, Sunny proposals, and run history index.

create table if not exists public.workspace_tasks (
    id text primary key,
    user_id text not null,
    title text not null,
    note text null,
    start_at text null,
    end_at text null,
    duration_minutes integer null,
    deadline text null,
    due_label text null,
    priority text not null default 'P2',
    task_type text not null default 'flexible' check (task_type in ('fixed', 'flexible')),
    agent text not null default 'task',
    status text not null default 'pending' check (status in ('pending', 'completed')),
    created_at timestamptz not null default now(),
    completed_at timestamptz null
);

create index if not exists idx_workspace_tasks_user_created
    on public.workspace_tasks (user_id, created_at asc);

create table if not exists public.workspace_routines (
    id text primary key,
    user_id text not null,
    title text not null,
    days jsonb not null default '[]'::jsonb,
    start_time text not null,
    end_time text not null,
    created_at timestamptz not null default now()
);

create index if not exists idx_workspace_routines_user_created
    on public.workspace_routines (user_id, created_at asc);

create table if not exists public.workspace_memories (
    id text primary key,
    user_id text not null,
    category text not null check (category in ('Preferences', 'People', 'Goals', 'Routines')),
    text text not null,
    created_at timestamptz not null default now()
);

create index if not exists idx_workspace_memories_user_created
    on public.workspace_memories (user_id, created_at desc);

create table if not exists public.workspace_activities (
    id text primary key,
    user_id text not null,
    agent text not null,
    text text not null,
    created_at timestamptz not null default now()
);

create index if not exists idx_workspace_activities_user_created
    on public.workspace_activities (user_id, created_at desc);

create table if not exists public.sunny_proposals (
    proposal_id text primary key,
    owner_id text not null,
    plan jsonb not null default '{}'::jsonb,
    requires_approval boolean not null default true,
    applied boolean not null default false,
    status text not null default 'pending' check (status in ('pending', 'approved', 'rejected')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists idx_sunny_proposals_owner_created
    on public.sunny_proposals (owner_id, created_at desc);

create index if not exists idx_runs_owner_created_at
    on public.runs (owner_id, created_at desc);

-- Row-Level Security policies scoped strictly by owner/user_id.
alter table public.workspace_tasks enable row level security;
alter table public.workspace_routines enable row level security;
alter table public.workspace_memories enable row level security;
alter table public.workspace_activities enable row level security;
alter table public.sunny_proposals enable row level security;

drop policy if exists workspace_tasks_owner_all on public.workspace_tasks;
create policy workspace_tasks_owner_all
    on public.workspace_tasks
    for all
    using (auth.uid()::text = user_id)
    with check (auth.uid()::text = user_id);

drop policy if exists workspace_routines_owner_all on public.workspace_routines;
create policy workspace_routines_owner_all
    on public.workspace_routines
    for all
    using (auth.uid()::text = user_id)
    with check (auth.uid()::text = user_id);

drop policy if exists workspace_memories_owner_all on public.workspace_memories;
create policy workspace_memories_owner_all
    on public.workspace_memories
    for all
    using (auth.uid()::text = user_id)
    with check (auth.uid()::text = user_id);

drop policy if exists workspace_activities_owner_all on public.workspace_activities;
create policy workspace_activities_owner_all
    on public.workspace_activities
    for all
    using (auth.uid()::text = user_id)
    with check (auth.uid()::text = user_id);

drop policy if exists sunny_proposals_owner_all on public.sunny_proposals;
create policy sunny_proposals_owner_all
    on public.sunny_proposals
    for all
    using (auth.uid()::text = owner_id)
    with check (auth.uid()::text = owner_id);

grant select, insert, update, delete on table public.workspace_tasks to service_role;
grant select, insert, update, delete on table public.workspace_routines to service_role;
grant select, insert, update, delete on table public.workspace_memories to service_role;
grant select, insert, update, delete on table public.workspace_activities to service_role;
grant select, insert, update, delete on table public.sunny_proposals to service_role;
