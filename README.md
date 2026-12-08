# JobPilot

An agentic job-application system: it ingests live postings, and — through a
real browser — plans and executes the multi-step flow of filling out a job
application on Greenhouse or Lever, with Gemini selecting each action from a
typed, validated action space. Every step of every run is persisted and
replayable. **It is dry-run by default and by design**: the agent fills the
form, verifies every field, screenshots the completed application, and stops
immediately before the submit click, leaving submission to a human.

## Measured (2026-08-19, dry-run, synthetic profile)

Over **21 live Greenhouse postings** across 21 company boards
([full report](docs/measured_run.md), raw traces in the run store):

- **4 completed end-to-end** — every required field filled and
  verified, gated at the submit click with a full-form screenshot.
- **15 correctly handed to a human**, each carrying the exact
  question the profile could not answer (zip code, "Why this company?",
  required gender identity, years of management…). Zero invented answers —
  with a richer real profile most of these complete; refusing is the
  designed behavior, not a failure mode.
- **2 failed**: one careers-site wrapper with no reachable form; one run
  killed by a malformed model response (that failure mode is now recovered
  in-loop and pinned by a test).
- Across all 210 agent steps: **0 invalid actions, 0
  verification failures**.

On the 30-page fixture corpus, the next-action eval scores **28/30 PASS,
2 weak, 0 fail**. Lever is verified by live dry-run (upload → parser
prefill → radio groups → grounded refusal); Greenhouse carries the
measured corpus.

## How it works

```
posting URL
   │
   ▼
ATS adapter (greenhouse | lever) ── recognizes the board, finds the form
   │
   ▼
┌──────────────── agent loop (bounded) ─────────────────┐
│  serialize(page)     interactive elements only,       │
│      │               stable refs, labels, options     │
│      ▼                                                │
│  Gemini ──────────── constrained to the typed action  │
│      │               space via structured output      │
│      ▼                                                │
│  validate ────────── ref must exist, option must be   │
│      │               offered, upload must be a         │
│      │               profile file; invalid → re-prompt │
│      ▼                                                │
│  execute (Playwright)                                 │
│      ▼                                                │
│  verify ──────────── re-read the element: did the     │
│      │               value actually land?             │
│      ▼                                                │
│  persist step ────── snapshot, raw output, action,    │
│                      result, verification, latency,   │
│                      tokens → runs / run_steps        │
└───────────────────────────────────────────────────────┘
   │
   ▼
terminal: ready_to_submit (dry-run gate) · needs_human · submitted
          failed · budget_exhausted
```

Design decisions that carry the system:

- **The model never sees a CSS selector.** The page serializer walks
  interactive elements only, assigns each a stable `ref` (`e7`) stored on
  the DOM node, and the model can only name refs from the snapshot it was
  just shown. The action space is closed; every action is validatable
  before execution. Label association runs `<label for>` → wrapping label →
  aria-label/labelledby → placeholder → fieldset legend → nearest preceding
  text, with radio/checkbox options carrying their group's question
  ("Yes — Are you authorized to work…").
- **Two-layer validation.** Gemini emits a flat `WireAction` under a
  structured-output schema; `parse_wire` builds the typed union
  (`Fill · Select · Click · Upload · Scroll · Finish · RequestHuman`), then
  snapshot validation rejects anything the page didn't offer. Rejections
  are fed back to the model with the reason and counted (invalid-action
  rate is a first-class metric).
- **Post-action verification.** The model's belief that an action worked is
  never trusted: fills are re-read, selects re-checked, clicks must produce
  observable change. Styled upload widgets that replace the file input on
  success are recognized as such. Verification-failure rate is the second
  metric.
- **Grounding, enforced by refusal.** The agent may phrase answers from
  `profile.yaml`; it may never invent one. A question the profile does not
  answer terminates the run as `needs_human`, carrying the exact question.
  No guessed graduation dates, salary numbers, or visa status — building
  the refusal path deliberately is the point.
- **Dry-run is a gate, not a mode.** The submit click is intercepted at the
  last instant, after the form is filled and verified; the run ends
  `ready_to_submit` with a full-page screenshot. The HTTP API cannot
  disable it at all; the CLI requires an explicit `--live` flag. Most ATS
  platforms prohibit automated submission — preparing applications for
  human review is both the defensible design and the more useful product.
- **Captchas are never solved.** Detected → `needs_human`. A captcha
  *widget* near the submit button doesn't halt a dry run (the gate stops
  first); a captcha *wall* with no form behind it does.

## Evidence

- **Fixture corpus** — 30 real Greenhouse application pages (15 companies)
  under `tests/fixtures/greenhouse/`, refetchable with
  `scripts/fetch_fixtures.py`.
- **Next-action evals** — `python -m jobpilot.evals` serializes each
  fixture, asks the model for the next action, and grades it: **28/30 PASS,
  2 weak, 0 fail** on the current prompt+serializer (the two weak are dead
  pages where the model reasonably asked for a human). Prompt or serializer
  changes show their regressions here in minutes.
- **Trace replay** — `python -m jobpilot.agent.replay <run_id>` re-walks a
  stored run offline with zero model calls and zero network, re-running
  both validation layers against the stored snapshots and flagging
  divergence.
- **Measured run** — see [docs/measured_run.md](docs/measured_run.md) and
  the numbers above.

## Run it

Requires Python 3.9+.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium
```

**Apply to one posting (dry run):**

```bash
cp profile.example.yaml profile.yaml   # then fill in real values
python -m jobpilot.apply "https://job-boards.greenhouse.io/<board>/jobs/<id>" \
    --title "Software Engineer" --company "Acme"
```

The run ends with a screenshot of the completed form and a full trace. Only
`--live` submits, and it warns before doing so.

**The service:**

```bash
bash scripts/dev.sh --reload    # http://127.0.0.1:8000, OpenAPI at /docs
```

- `GET /api/search?query=…&source=greenhouse` — scrape postings (persists
  to Supabase when configured)
- `POST /api/runs {"apply_url": …}` — start a dry-run application; poll
  `GET /api/runs/{id}` for status and the step-by-step trace
- Dashboard at `/` for searching postings.

**Scrape the boards:**

```bash
python -m jobpilot.cli "python developer"                  # RemoteOK, CSV
python -m jobpilot.cli "engineer" -s greenhouse --supabase # GH boards → Postgres
```

| source       | key needed? | notes                                        |
|--------------|-------------|----------------------------------------------|
| `remoteok`   | no          | Free public JSON feed. Default.              |
| `greenhouse` | no          | Public boards API; boards via `JOBPILOT_GH_BOARDS`. |
| `lever`      | no          | Public postings API; `JOBPILOT_LEVER_BOARDS`. |
| `linkedin`   | yes         | Via the Apify actor `crawlworks/linkedin-jobs-scraper`. |

Reading postings uses these boards' public JSON endpoints on purpose — it's
politer and more reliable than scraping listing HTML. The *application* is
genuinely UI-driven; that's the part that needs a browser.

## Configuration

Environment only (a local `.env` is read and gitignored). No credential is
ever a literal in this repo.

| variable               | needed for                                   |
|------------------------|----------------------------------------------|
| `GEMINI_API_KEY`       | the agent (action selection)                 |
| `GEMINI_MODEL`         | optional; defaults to `gemini-2.5-flash`     |
| `SUPABASE_URL`         | Postgres-backed jobs + run traces            |
| `SUPABASE_SERVICE_KEY` | Postgres-backed jobs + run traces            |
| `APIFY_API_TOKEN`      | the `linkedin` source                        |

Without Supabase credentials, run traces land in `.jobpilot/runs.db`
(SQLite) with an identical shape; searches still work and simply aren't
persisted.

## Data model

`supabase/migrations/` defines four tables: `jobs` (postings, keyed by a
content fingerprint so re-ingesting is `ON CONFLICT DO NOTHING`),
`profiles`, `runs` (one application attempt: status, dry-run flag, budget,
failure category), and `run_steps` — the heart of the system's
debuggability: per step, the page snapshot, the model's raw output, the
validated action, the execution result, the verification verdict, latency,
and token counts. The invalid-action and verification-failure rates are
queries over `run_steps.outcome`. RLS is enabled with no policies; only the
service role reaches the database.

## Politeness and terms

- One navigation per domain per second, enforced by a throttle.
- Dry-run by default everywhere; the API can't disable it.
- Captcha → human, always.
- Automated *submission* is against most ATS platforms' terms — which is
  why the product decision is to prepare applications, not send them.

## Testing

```bash
.venv/bin/python -m pytest tests -q          # 47 tests; browser ones need Chromium
python -m jobpilot.evals                     # model-in-the-loop fixture evals
```

The deterministic loop tests drive the real loop against a local fixture
form with a scripted selector — validation retry, verification, the
dry-run gate, budget exhaustion, and the refusal path are all pinned
without a model call.

## Project layout

```
jobpilot/
  agent/
    serializer.py    # page → compact labeled snapshot, stable refs
    actions.py       # WireAction (model schema) + typed union + validation
    executor.py      # action → Playwright + post-action verification
    llm.py           # Gemini structured-output selector
    loop.py          # bounded run loop, dry-run gate, terminal states
    store.py         # runs/run_steps → Supabase or SQLite
    profile.py       # grounded applicant facts; the only answer source
    browser.py       # persistent Chromium context + domain throttle
    replay.py        # offline trace replay
  ats/               # greenhouse.py, lever.py adapters
  sources/           # remoteok, greenhouse, lever, linkedin (Apify)
  storage/           # jobs → Supabase (ON CONFLICT DO NOTHING) or CSV/JSON
  api.py             # FastAPI service (search + runs)
  apply.py           # CLI: apply to one posting
  evals.py           # next-action evals over the fixture corpus
scripts/             # fetch_fixtures.py, measured_run.py, dev.sh
supabase/migrations/ # schema
tests/               # 47 tests + 30-page fixture corpus
```
