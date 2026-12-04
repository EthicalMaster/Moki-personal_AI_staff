-- MOKI workflow runs and ordered SSE events schema for Supabase PostgreSQL.

create table if not exists public.runs (
    run_id text primary key,
    owner_id text not null,
    message text not null,
    status text not null check (status in ('queued', 'running', 'awaiting_approval', 'completed', 'failed')),
    last_seq integer not null default 0 check (last_seq >= 0),
    current_proposal_id text null,
    approved_proposal_id text null,
    approval_decision text null check (approval_decision in ('approve', 'reject')),
    approval_claimed_at timestamptz null,
    approval_claim_generation bigint not null default 0 check (approval_claim_generation >= 0),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists idx_runs_owner_id on public.runs (owner_id);

create table if not exists public.run_events (
    id bigint generated always as identity primary key,
    run_id text not null references public.runs (run_id) on delete cascade,
    seq integer not null check (seq >= 1),
    type text not null check (type in ('change_understood', 'conflict_found', 'proposal_ready', 'plan_saved', 'run_failed')),
    data jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    unique (run_id, seq)
);

create index if not exists idx_run_events_run_id_seq on public.run_events (run_id, seq);

-- Atomically allocate next monotonic seq, persist event, and update run metadata.
drop function if exists public.append_run_event(text, text, jsonb);
create or replace function public.append_run_event(
    p_run_id text,
    p_event_type text,
    p_data jsonb default '{}'::jsonb,
    p_approval_claim_generation bigint default null
)
returns table (
    run_id text,
    seq integer,
    type text,
    data jsonb
)
language plpgsql
security definer
set search_path = public
as $$
declare
    v_run public.runs%rowtype;
    v_next_seq integer;
    v_proposal_id text;
begin
    if p_event_type is null or p_event_type not in (
        'change_understood',
        'conflict_found',
        'proposal_ready',
        'plan_saved',
        'run_failed'
    ) then
        raise exception 'INVALID_INPUT: Unsupported event type %.', p_event_type using errcode = '22023';
    end if;

    select * into v_run
    from public.runs r
    where r.run_id = p_run_id
    for update;

    if not found then
        raise exception 'NOT_FOUND: Run % not found.', p_run_id using errcode = 'P0002';
    end if;

    if v_run.status in ('completed', 'failed') then
        raise exception 'CONFLICT: Run % is already in terminal status %.', p_run_id, v_run.status
            using errcode = 'P0001';
    end if;

    if p_approval_claim_generation is not null and v_run.approval_claim_generation <> p_approval_claim_generation then
        raise exception 'CONFLICT: Stale approval claim generation % for run %.', p_approval_claim_generation, p_run_id
            using errcode = 'P0001';
    end if;

    if v_run.approval_decision is not null and p_approval_claim_generation is null then
        raise exception 'CONFLICT: Approval claim generation is required for run %.', p_run_id
            using errcode = 'P0001';
    end if;

    v_proposal_id := nullif(btrim(coalesce(p_data ->> 'proposal_id', '')), '');

    if p_event_type = 'proposal_ready' and v_proposal_id is null then
        raise exception 'CONFLICT: proposal_ready requires a non-empty proposal_id for run %.', p_run_id
            using errcode = 'P0001';
    end if;

    if p_event_type in ('plan_saved', 'run_failed') then
        if v_run.approval_decision is not null then
            if v_proposal_id is null then
                raise exception 'CONFLICT: % requires a non-empty proposal_id for run %.', p_event_type, p_run_id
                    using errcode = 'P0001';
            end if;
            if v_run.approved_proposal_id is distinct from v_proposal_id then
                raise exception 'CONFLICT: Proposal % does not match approved proposal % for run %.', v_proposal_id, v_run.approved_proposal_id, p_run_id
                    using errcode = 'P0001';
            end if;
        end if;

        if v_proposal_id is not null and exists (
            select 1
            from public.run_events e
            where e.run_id = p_run_id
              and e.type in ('plan_saved', 'run_failed')
              and e.data ->> 'proposal_id' = v_proposal_id
        ) then
            raise exception 'CONFLICT: Terminal event already recorded for proposal %.', v_proposal_id
                using errcode = 'P0001';
        end if;
    end if;

    v_next_seq := v_run.last_seq + 1;

    insert into public.run_events (run_id, seq, type, data)
    values (p_run_id, v_next_seq, p_event_type, coalesce(p_data, '{}'::jsonb));

    update public.runs r
    set
        last_seq = v_next_seq,
        updated_at = now(),
        status = case
            when p_event_type = 'proposal_ready' then 'awaiting_approval'
            when p_event_type = 'plan_saved' then 'completed'
            when p_event_type = 'run_failed' then 'failed'
            else r.status
        end,
        current_proposal_id = case
            when p_event_type = 'proposal_ready' and v_proposal_id is not null then v_proposal_id
            else r.current_proposal_id
        end,
        approved_proposal_id = case
            when p_event_type = 'proposal_ready' and v_proposal_id is not null then null
            else r.approved_proposal_id
        end,
        approval_decision = case
            when p_event_type = 'proposal_ready' and v_proposal_id is not null then null
            else r.approval_decision
        end,
        approval_claimed_at = case
            when p_event_type = 'proposal_ready' and v_proposal_id is not null then null
            else r.approval_claimed_at
        end
    where r.run_id = p_run_id;

    return query
    select p_run_id, v_next_seq, p_event_type, coalesce(p_data, '{}'::jsonb);
end;
$$;

-- Atomically record an approval/rejection decision or return idempotent replay.
drop function if exists public.record_run_approval(text, text, text);
create or replace function public.record_run_approval(
    p_run_id text,
    p_proposal_id text,
    p_decision text,
    p_claim_ttl_seconds double precision default 30.0
)
returns table (
    run_id text,
    owner_id text,
    message text,
    status text,
    created_at timestamptz,
    updated_at timestamptz,
    last_seq integer,
    current_proposal_id text,
    approved_proposal_id text,
    approval_decision text,
    approval_claimed_at timestamptz,
    approval_claim_generation bigint,
    idempotent_replay boolean
)
language plpgsql
security definer
set search_path = public
as $$
declare
    v_run public.runs%rowtype;
begin
    if p_decision is null or p_decision not in ('approve', 'reject') then
        raise exception 'INVALID_INPUT: p_decision must be approve or reject.' using errcode = '22023';
    end if;

    select * into v_run
    from public.runs r
    where r.run_id = p_run_id
    for update;

    if not found then
        raise exception 'NOT_FOUND: Run % not found.', p_run_id using errcode = 'P0002';
    end if;

    if v_run.approval_decision is not null then
        if v_run.approved_proposal_id = p_proposal_id and v_run.approval_decision = p_decision then
            if v_run.status = 'running' and (
                v_run.approval_claimed_at is null
                or clock_timestamp() - v_run.approval_claimed_at >= make_interval(secs => greatest(p_claim_ttl_seconds, 0.0))
            ) then
                update public.runs r
                set
                    approval_claimed_at = clock_timestamp(),
                    approval_claim_generation = r.approval_claim_generation + 1,
                    updated_at = now()
                where r.run_id = p_run_id
                returning * into v_run;

                return query
                select
                    v_run.run_id,
                    v_run.owner_id,
                    v_run.message,
                    v_run.status,
                    v_run.created_at,
                    v_run.updated_at,
                    v_run.last_seq,
                    v_run.current_proposal_id,
                    v_run.approved_proposal_id,
                    v_run.approval_decision,
                    v_run.approval_claimed_at,
                    v_run.approval_claim_generation,
                    false;
                return;
            end if;

            return query
            select
                v_run.run_id,
                v_run.owner_id,
                v_run.message,
                v_run.status,
                v_run.created_at,
                v_run.updated_at,
                v_run.last_seq,
                v_run.current_proposal_id,
                v_run.approved_proposal_id,
                v_run.approval_decision,
                v_run.approval_claimed_at,
                v_run.approval_claim_generation,
                true;
            return;
        end if;

        if v_run.approved_proposal_id = p_proposal_id then
            raise exception 'CONFLICT: Proposal % already has a % decision.', p_proposal_id, v_run.approval_decision
                using errcode = 'P0001';
        end if;

        raise exception 'CONFLICT: Run % already recorded a decision for proposal %.', p_run_id, v_run.approved_proposal_id
            using errcode = 'P0001';
    end if;

    if v_run.status <> 'awaiting_approval' then
        raise exception 'CONFLICT: Run % is in % status and is not awaiting approval.', p_run_id, v_run.status
            using errcode = 'P0001';
    end if;

    if v_run.current_proposal_id is null or v_run.current_proposal_id <> p_proposal_id then
        raise exception 'CONFLICT: Proposal % does not match the active proposal for run %.', p_proposal_id, p_run_id
            using errcode = 'P0001';
    end if;

    update public.runs r
    set
        status = 'running',
        approved_proposal_id = p_proposal_id,
        approval_decision = p_decision,
        approval_claimed_at = clock_timestamp(),
        approval_claim_generation = r.approval_claim_generation + 1,
        updated_at = now()
    where r.run_id = p_run_id
    returning * into v_run;

    return query
    select
        v_run.run_id,
        v_run.owner_id,
        v_run.message,
        v_run.status,
        v_run.created_at,
        v_run.updated_at,
        v_run.last_seq,
        v_run.current_proposal_id,
        v_run.approved_proposal_id,
        v_run.approval_decision,
        v_run.approval_claimed_at,
        v_run.approval_claim_generation,
        false;
end;
$$;

-- Row-Level Security policies (service_role bypasses RLS for backend writes).
alter table public.runs enable row level security;
alter table public.run_events enable row level security;

drop policy if exists runs_owner_select on public.runs;
create policy runs_owner_select
    on public.runs
    for select
    using (auth.uid()::text = owner_id);

drop policy if exists run_events_owner_select on public.run_events;
create policy run_events_owner_select
    on public.run_events
    for select
    using (
        exists (
            select 1
            from public.runs r
            where r.run_id = run_events.run_id
              and r.owner_id = auth.uid()::text
        )
    );

revoke all on function public.append_run_event(text, text, jsonb, bigint) from public, anon, authenticated;
grant execute on function public.append_run_event(text, text, jsonb, bigint) to service_role;

revoke all on function public.record_run_approval(text, text, text, double precision) from public, anon, authenticated;
grant execute on function public.record_run_approval(text, text, text, double precision) to service_role;

-- Backend service role table permissions
GRANT USAGE ON SCHEMA public TO service_role;

GRANT SELECT, INSERT, UPDATE
ON TABLE public.runs, public.run_events
TO service_role;