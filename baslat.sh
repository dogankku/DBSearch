#!/usr/bin/env bash
# macOS / Linux için tek komutla başlatma:  bash baslat.sh
set -e
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Python 3 bulunamadı. https://www.python.org/downloads/"; exit 1; }
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
python -m pip install -q --upgrade pip
python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
python -m app.worker &
WORKER=$!
trap 'kill $WORKER 2>/dev/null' EXIT
echo "Panel: http://localhost:8000"
python -m uvicorn app.main:app --port 8000
