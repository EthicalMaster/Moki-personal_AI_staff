-- MOKI Phase C migration: extend run/event constraints for orchestration & add persistent notifications.

-- 1. Extend public.runs.status check constraint to allow 'cancelled'.
alter table public.runs
    drop constraint if exists runs_status_check;

alter table public.runs
    add constraint runs_status_check
    check (status in ('queued', 'running', 'awaiting_approval', 'completed', 'failed', 'cancelled'));

-- 2. Extend public.run_events.type check constraint to match backend schemas.EventType.
alter table public.run_events
    drop constraint if exists run_events_type_check;

alter table public.run_events
    add constraint run_events_type_check
    check (type in (
        'change_understood',
        'conflict_found',
        'proposal_ready',
        'plan_saved',
        'run_failed',
        'needs_clarification',
        'request_understood',
        'execution_plan_created',
        'delegation_started',
        'specialist_started',
        'specialist_completed',
        'specialist_failed',
        'review_started',
        'review_passed',
        'revision_requested',
        'final_response_ready',
        'notification_created',
        'run_cancelled'
    ));

-- 3. Replace append_run_event to validate all EventType values and handle final_response_ready / run_cancelled.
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
        'run_failed',
        'needs_clarification',
        'request_understood',
        'execution_plan_created',
        'delegation_started',
        'specialist_started',
        'specialist_completed',
        'specialist_failed',
        'review_started',
        'review_passed',
        'revision_requested',
        'final_response_ready',
        'notification_created',
        'run_cancelled'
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

    if v_run.status in ('completed', 'failed', 'cancelled') then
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
            when p_event_type in ('plan_saved', 'final_response_ready') then 'completed'
            when p_event_type = 'run_failed' then 'failed'
            when p_event_type = 'run_cancelled' then 'cancelled'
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

revoke all on function public.append_run_event(text, text, jsonb, bigint) from public, anon, authenticated;
grant execute on function public.append_run_event(text, text, jsonb, bigint) to service_role;

-- 4. Persistent user-scoped notifications table.
create table if not exists public.notifications (
    id text primary key,
    user_id text not null,
    type text not null check (type in (
        'task_created',
        'task_completed',
        'schedule_updated',
        'approval_required',
        'agent_started',
        'agent_completed',
        'agent_failed',
        'review_revision',
        'orchestration_completed',
        'orchestration_failed',
        'system'
    )),
    title text not null,
    message text not null,
    read boolean not null default false,
    created_at timestamptz not null default now(),
    related_run_id text null,
    related_task_id text null,
    dedupe_key text null,
    metadata jsonb not null default '{}'::jsonb
);

create index if not exists idx_notifications_user_created
    on public.notifications (user_id, created_at desc);

create index if not exists idx_notifications_user_unread
    on public.notifications (user_id, created_at desc)
    where read = false;

create unique index if not exists uq_notifications_user_dedupe
    on public.notifications (user_id, dedupe_key)
    where dedupe_key is not null;

alter table public.notifications enable row level security;

drop policy if exists notifications_owner_select on public.notifications;
create policy notifications_owner_select
    on public.notifications
    for select
    using (auth.uid()::text = user_id);

drop policy if exists notifications_owner_update on public.notifications;
create policy notifications_owner_update
    on public.notifications
    for update
    using (auth.uid()::text = user_id)
    with check (auth.uid()::text = user_id);

drop policy if exists notifications_owner_delete on public.notifications;
create policy notifications_owner_delete
    on public.notifications
    for delete
    using (auth.uid()::text = user_id);

grant select, insert, update, delete
on table public.notifications
to service_role;
