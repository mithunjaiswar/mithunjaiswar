#!/usr/bin/env bash
# Mac / Linux: ./start.sh, or ./start.sh phone to open it from a phone on the same Wi-Fi (needs Python 3.11+ and, the first time, Node 22+)
set -euo pipefail
cd "$(dirname "$0")"
if [ "${1:-}" = icon ]; then          # Mac: put double-click files on the Desktop
  mk() {
    { echo '#!/bin/bash'; printf 'cd %q || { echo "TradeMind folder nahi mila. Folder hataya ho to icon dobara banayein."; read -r; exit 1; }\n' "$PWD"; cat <<EOF
U=http://localhost:${PORT:-8000}
if curl -sf -o /dev/null "\$U/healthz"; then echo "App pehle se chal raha hai."; open "\$U"; exit 0; fi
( for i in {1..900}; do sleep 1; curl -sf -o /dev/null "\$U/healthz" && { open "\$U"; break; }; done ) &
W=\$!
bash start.sh $2
kill \$W 2>/dev/null
echo; echo "App band ho gaya. Ye window band kar sakte hain."
EOF
    } > "$HOME/Desktop/$1.command"
    chmod +x "$HOME/Desktop/$1.command"
  }
  mk TradeMind ""; mk "TradeMind Phone" phone
  echo "Desktop par ban gaye: TradeMind aur TradeMind Phone. Double-click karke kholein."
  exit 0
fi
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
HOST=127.0.0.1 PORT=${PORT:-8000}
echo "TradeMind AI: http://localhost:$PORT   (band karne ke liye Ctrl+C)"
if [ "${1:-}" = phone ]; then
  IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}' || true)
  [ -n "$IP" ] || { echo "Wi-Fi address nahi mila. Wi-Fi on karke dobara chalayein."; exit 1; }
  HOST=0.0.0.0
  echo; echo "Phone par kholein (same Wi-Fi): http://$IP:$PORT"
  backend/.venv/bin/python -c 'import segno,sys; segno.make(sys.argv[1]).terminal(compact=True)' "http://$IP:$PORT" || true
  echo "Sirf apne ghar ke Wi-Fi par chalayein, public ya office Wi-Fi par nahi."
fi
cd backend && exec .venv/bin/python -m uvicorn app.main:app --host "$HOST" --port "$PORT" --log-level warning --no-server-header
