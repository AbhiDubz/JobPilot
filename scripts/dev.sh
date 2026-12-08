#!/usr/bin/env bash
# Start the JobPilot API for local development.
#
# Uses the .venv packages via PYTHONPATH rather than activating the venv:
# the sandboxed preview runner cannot read .venv/pyvenv.cfg, which breaks
# the normal venv bootstrap. Same interpreter, same packages, no bootstrap.
set -euo pipefail

cd "$(dirname "$0")/.."
SITE_PACKAGES="$(pwd)/.venv/lib/python3.9/site-packages"

if [ ! -d "$SITE_PACKAGES" ]; then
  echo "No .venv found. Run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

export PYTHONPATH="$SITE_PACKAGES:${PYTHONPATH:-}"
exec /usr/bin/python3 -m uvicorn jobpilot.api:app --host 127.0.0.1 --port 8000 "$@"
