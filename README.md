# JobPilot

Search job boards, save the postings worth applying to, and track every
application from *saved* to *offer*. JobPilot normalizes listings from
different boards into one schema and deduplicates them. Use it from the web
dashboard or the CLI (which writes CSV or JSON).

## Quick start (web dashboard)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m jobpilot.web
# open http://127.0.0.1:5050
```

- **Search** by filling in one sentence: *Find [keywords] jobs in [location]
  on [board]*. Results come back as scannable strips you can filter to ones
  with pay listed and sort by newest, pay or company.
- **Click any job** to read the full description, then **Save** it.
- **Board** tab: every saved job sits in one of five bays (*Saved, Applied,
  Interviewing, Offer, Rejected*). Drag a job between bays, or use the ‹ › buttons
  or arrow keys. Open a job to keep notes (referral, recruiter, interview
  dates). Filter the board and **export it as CSV**.
- Saved jobs live in `jobpilot.local.db` (SQLite) in the project folder. It's
  gitignored and never leaves your machine. Point it elsewhere with `JOBPILOT_DB`.

The dashboard runs on port **5050** because macOS's AirPlay Receiver already
uses Flask's default port 5000. Use `PORT=8000 python -m jobpilot.web` to pick
another.

## Sources

| name       | key needed? | notes                                                        |
|------------|-------------|--------------------------------------------------------------|
| `remoteok` | no          | Free public JSON feed. **Default.** Works out of the box.    |
| `linkedin` | yes         | Via the Apify actor `crawlworks/linkedin-jobs-scraper`.      |

> LinkedIn and Indeed actively block direct scraping, so `linkedin` delegates
> to Apify. Everything works without it: `remoteok` needs no credentials.

To turn on LinkedIn, copy `.env.example` to `.env` and paste your Apify token.
Both the dashboard and the CLI read `.env` automatically, and `.env` is
gitignored. The dashboard tells you if a source still needs setup.

## CLI usage

```bash
# Scrape 25 Python jobs from RemoteOK into jobs.csv (append + dedupe)
python -m jobpilot.cli "python developer"

# Filter by location, cap results, write JSON
python -m jobpilot.cli "data engineer" --location remote --limit 10 --output jobs.json

# Use the LinkedIn (Apify) source (needs APIFY_API_TOKEN in .env or your env)
python -m jobpilot.cli "python" --source linkedin --location Washington --limit 5

# Start a fresh file instead of appending
python -m jobpilot.cli "react" --overwrite
```

### Options

| flag                | default     | meaning                                  |
|---------------------|-------------|------------------------------------------|
| `query` (positional)| —           | search terms                             |
| `-l, --location`    | *(empty)*   | location filter                          |
| `-s, --source`      | `remoteok`  | which job board                          |
| `-n, --limit`       | `25`        | max postings                             |
| `-o, --output`      | `jobs.csv`  | output file (`.csv` or `.json`)          |
| `--overwrite`       | off         | replace file instead of append + dedupe  |

## Use it as a library

```python
from jobpilot import get_source, save

jobs = list(get_source("remoteok").fetch("python", location="remote", limit=20))
save(jobs, "jobs.csv")
```

## Adding a new job board

Create a class in `jobpilot/sources/` that subclasses `JobSource`, implement
`fetch()` to yield `Job` objects, and register it in
`jobpilot/sources/__init__.py`. That's it: the CLI and the dashboard pick it
up automatically. If it needs a key, override `setup_problem()` so the
dashboard can explain what's missing.

## Tests

```bash
pip install pytest
python -m pytest -q
```

## Project layout

```
jobpilot/
  models.py            # Job dataclass + dedup fingerprint
  storage.py           # CSV/JSON writers with cross-run dedup
  tracker.py           # saved jobs, status + notes (SQLite)
  config.py            # loads .env
  cli.py               # command-line entry point
  web.py               # Flask dashboard + JSON API
  templates/index.html # the dashboard UI
  sources/
    base.py            # JobSource abstract base
    remoteok.py        # RemoteOK (default, no key)
    linkedin_apify.py  # LinkedIn via Apify (optional, needs token)
```
