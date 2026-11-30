#!/usr/bin/env bash
# Open the trading-sim dashboard (macOS / Linux). First run sets up .venv.
set -euo pipefail
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -e ".[app]"
exec .venv/bin/python -m streamlit run app/main.py --server.headless false
