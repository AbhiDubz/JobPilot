# JobPilot

A small, extensible bot for scraping job postings. It normalizes listings from
different job boards into one schema, deduplicates them, and writes the results
to CSV or JSON.

## Sources

| name       | key needed? | notes                                                        |
|------------|-------------|--------------------------------------------------------------|
| `remoteok` | no          | Free public JSON feed. **Default.** Works out of the box.    |
| `linkedin` | yes         | Via the Apify actor `crawlworks/linkedin-jobs-scraper`.      |

> LinkedIn and Indeed actively block direct scraping, so `linkedin` delegates
> to Apify. Everything works without it — `remoteok` needs no credentials.

## Install

```bash
pip install -r requirements.txt
```

## Usage

```bash
# Scrape 25 Python jobs from RemoteOK into jobs.csv (append + dedupe)
python -m jobpilot.cli "python developer"

# Filter by location, cap results, write JSON
python -m jobpilot.cli "data engineer" --location remote --limit 10 --output jobs.json

# Use the LinkedIn (Apify) source — set the token first, never hardcode it
#   PowerShell:  $env:APIFY_API_TOKEN="apify_api_xxx"
#   bash:        export APIFY_API_TOKEN=apify_api_xxx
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
`jobpilot/sources/__init__.py`. That's it — the CLI picks it up automatically.

## Project layout

```
jobpilot/
  models.py            # Job dataclass + dedup fingerprint
  storage.py           # CSV/JSON writers with cross-run dedup
  cli.py               # command-line entry point
  sources/
    base.py            # JobSource abstract base
    remoteok.py        # RemoteOK (default, no key)
    linkedin_apify.py  # LinkedIn via Apify (optional, needs token)
```
