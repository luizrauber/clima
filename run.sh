#!/usr/bin/env bash
# Sobe o Clima Regional em http://127.0.0.1:8765
set -e
cd "$(dirname "$0")"
[ -d backend/.venv ] || { python3 -m venv backend/.venv && backend/.venv/bin/pip install -q -r backend/requirements.txt; }
exec backend/.venv/bin/uvicorn backend.app.main:app --host "${HOST:-127.0.0.1}" --port "${PORT:-8765}"
