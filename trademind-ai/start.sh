#!/usr/bin/env bash
# Mac / Linux: ./start.sh   (needs Python 3.11+ and, the first time, Node 22+)
set -euo pipefail
cd "$(dirname "$0")"
PY=$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3 || true)
[ -n "$PY" ] && "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 ya naya install karein: https://www.python.org/downloads/"; exit 1; }
if [ -f .env ]; then set -a; . ./.env; set +a; fi
backend/.venv/bin/python -m pip --version >/dev/null 2>&1 || "$PY" -m venv --clear backend/.venv
if ! cmp -s backend/requirements.txt backend/.venv/installed.txt; then
  echo "Packages install ho rahe hain, kuch minute lagenge..."
  backend/.venv/bin/python -m pip install -q --disable-pip-version-check -r backend/requirements.txt || { echo; echo "Packages install nahi hue. Upar likha error dekhein (internet bhi check karein), phir dobara chalayein."; exit 1; }
  cp backend/requirements.txt backend/.venv/installed.txt
fi
if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/public frontend/index.html -newer frontend/dist/index.html -print -quit)" ]; then
  command -v npm >/dev/null || { echo "Node.js 22 ya naya install karein: https://nodejs.org/"; exit 1; }
  (cd frontend && npm ci --no-audit --no-fund && npm run build)
fi
echo "TradeMind AI: http://localhost:${PORT:-8000}   (band karne ke liye Ctrl+C)"
cd backend && exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8000}" --log-level warning --no-server-header
