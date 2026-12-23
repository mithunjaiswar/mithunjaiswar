# Architecture

One Python process (FastAPI) serves the API, WebSocket, scheduler and the built React app. Keep it at one worker: the scheduler and feed live in the process.

- `backend/app/market`: NSE files, adjustment, calendar, AMFI, news, live quotes
- `backend/app/engines`: calculations only (portfolio, charges, indicators, patterns, backtest, paper, risk, finance, assistant)
- `backend/app/routes`: HTTP API · `importers.py`, `brokers.py`, `push.py`, `backup.py`, `security.py`
- `frontend/src`: React + TypeScript, ECharts and Lightweight Charts

**Database:** SQLite by default (`data/trademind.db`), PostgreSQL through `TM_DATABASE_URL`. Money is stored as exact decimals. Tables are created on start and missing columns are added; nothing is ever dropped.

**Real and demo:** every personal row carries a `space`; every query goes through `Ctx`, which filters by user and space.

**Security:** scrypt passwords, TOTP with replay guard, HttpOnly SameSite=Strict cookie, CSRF header, throttling, strict CSP, broker keys encrypted with `data/secret.key`. No order-placement code exists.

**Assistant:** rules compute every number. Claude, when enabled, only rewrites the text, and a reply containing a new number is rejected.

**Schedule (IST):** pre-market 08:30, news every 20 min 07 to 23, end of day 18:45 / 20:15 / 22:30, mutual funds 23:15, weekly Saturday 10:00, results every 6 min 08 to 23, IPO documents 09:10 / 14:10 / 20:10.
