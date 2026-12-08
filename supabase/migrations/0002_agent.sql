-- Stage 3 additions discovered while building the agent loop.

-- Dry run's happy ending: the form is filled, verified, screenshotted, and
-- the submit click was gated. Distinct from 'submitted' on purpose.
alter type public.run_status add value if not exists 'ready_to_submit';

alter table public.runs
    add column if not exists model text not null default '',
    add column if not exists final_screenshot text not null default '';

-- Timestamps arrive as ISO strings from the store layer.
alter table public.runs
    alter column started_at type timestamptz using started_at,
    alter column ended_at   type timestamptz using ended_at;
