#!/usr/bin/env sh
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || { echo "Setting up for first run..."; python3 -m venv .venv && .venv/bin/python -m pip install -q -r requirements.txt; }
exec .venv/bin/python run_server.py
