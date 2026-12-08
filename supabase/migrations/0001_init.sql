-- JobPilot Stage 0 schema.
--
-- jobs      : scraped postings. Primary key is the SHA-1 fingerprint computed
--             by Job.id, so cross-run dedupe is ON CONFLICT DO NOTHING rather
--             than read-the-whole-file-and-filter.
-- profiles  : the applicant facts the agent is allowed to use (Stage 4).
-- runs      : one application attempt against one posting (Stage 3).
-- run_steps : the per-step trace — snapshot, model output, action, result,
--             verification. This table is what makes a run debuggable, and
--             it is where the invalid-action and verification-failure rates
--             are computed from.

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------- jobs ----
create table if not exists public.jobs (
    id            text primary key,
    title         text        not null,
    company       text        not null,
    location      text        not null default '',
    url           text        not null default '',
    source        text        not null default '',
    description   text        not null default '',
    salary        text        not null default '',
    tags          text[]      not null default '{}',
    posted_at     text        not null default '',
    scraped_at    timestamptz not null default now(),
    first_seen_at timestamptz not null default now()
);

create index if not exists jobs_source_idx     on public.jobs (source);
create index if not exists jobs_company_idx    on public.jobs (company);
create index if not exists jobs_first_seen_idx on public.jobs (first_seen_at desc);

-- ------------------------------------------------------------ profiles ----
create table if not exists public.profiles (
    id                 uuid primary key default gen_random_uuid(),
    label              text not null default 'default',
    full_name          text not null default '',
    email              text not null default '',
    phone              text not null default '',
    links              jsonb not null default '{}'::jsonb,
    resume_path        text not null default '',
    work_authorization text not null default '',
    -- Recurring free-text answers the agent may phrase but never invent.
    answers            jsonb not null default '{}'::jsonb,
    -- Per-company overrides layered on top of `answers`.
    company_overrides  jsonb not null default '{}'::jsonb,
    created_at         timestamptz not null default now(),
    updated_at         timestamptz not null default now()
);

create unique index if not exists profiles_label_idx on public.profiles (label);

-- ---------------------------------------------------------------- runs ----
do $$ begin
    create type public.run_status as enum (
        'pending', 'running', 'submitted', 'needs_human',
        'failed', 'budget_exhausted'
    );
exception when duplicate_object then null; end $$;

create table if not exists public.runs (
    id             uuid primary key default gen_random_uuid(),
    job_id         text references public.jobs (id) on delete set null,
    profile_id     uuid references public.profiles (id) on delete set null,
    ats            text not null default '',      -- 'greenhouse' | 'lever'
    apply_url      text not null default '',
    status         public.run_status not null default 'pending',
    -- Dry run is the default everywhere: fill the form, screenshot it, stop
    -- before the submit click. Flipping this off is a deliberate act.
    dry_run        boolean not null default true,
    step_budget    integer not null default 40,
    steps_used     integer not null default 0,
    failure_reason text not null default '',
    failure_category text not null default '',    -- taxonomy bucket (Stage 6)
    started_at     timestamptz not null default now(),
    ended_at       timestamptz
);

create index if not exists runs_status_idx on public.runs (status);
create index if not exists runs_job_idx    on public.runs (job_id);

-- ----------------------------------------------------------- run_steps ----
do $$ begin
    create type public.step_outcome as enum (
        'ok', 'invalid_action', 'execution_failed', 'verification_failed'
    );
exception when duplicate_object then null; end $$;

create table if not exists public.run_steps (
    id                bigserial primary key,
    run_id            uuid not null references public.runs (id) on delete cascade,
    step_index        integer not null,
    url               text not null default '',
    -- Hash first so identical pages are cheap to spot; full snapshot kept so
    -- a run can be replayed with zero model calls and zero network (Stage 6).
    snapshot_hash     text not null default '',
    snapshot          jsonb,
    raw_model_output  jsonb,
    action            jsonb,
    result            jsonb,
    verification      jsonb,
    outcome           public.step_outcome not null default 'ok',
    error             text not null default '',
    latency_ms        integer,
    prompt_tokens     integer,
    completion_tokens integer,
    created_at        timestamptz not null default now(),
    unique (run_id, step_index)
);

create index if not exists run_steps_run_idx     on public.run_steps (run_id, step_index);
create index if not exists run_steps_outcome_idx on public.run_steps (outcome);

-- ----------------------------------------------------------------- RLS ----
-- Every table is reached only by the server using the service role, which
-- bypasses RLS. Enabling it with no policies means a leaked anon key reads
-- nothing.
alter table public.jobs      enable row level security;
alter table public.profiles  enable row level security;
alter table public.runs      enable row level security;
alter table public.run_steps enable row level security;
