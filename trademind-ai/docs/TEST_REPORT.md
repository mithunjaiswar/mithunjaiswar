# Test report (24 Dec 2026)

| Check | Result |
|---|---|
| Backend tests, SQLite | 91 passed |
| API and database tests, PostgreSQL | 34 passed |
| Browser flows, Chromium | 20 passed |
| 39 pages at 360, 390, 430, 768, 1024, 1440, 1920 px (demo) | 273 passed |
| 39 pages, empty real account, 390 and 1440 px | 78 passed |
| 39 pages, light theme, 390 px | 39 passed |
| TypeScript and production build | Passed |
| Fresh install with `start.sh` and first data load | Passed; 738 sessions in about 5 minutes with NSE files already cached, so a first download takes longer |
| Docker, PostgreSQL, Caddy HTTPS on localhost | Passed (test machine's proxy certificate was added to the test copy only) |

Page checks look for script errors, failed requests, sideways overflow, `undefined`/`NaN`, and unnamed controls.

Covered: charges by hand, FIFO, splits, XIRR against a published example, equity reconciliation, indicators against separate formulas, 22 candle shapes, no look-ahead, gap stops, paper-trade limits, import duplicates, holdings mismatch, login on every API route, 2-step login replay, demo/real separation, backup and restore, Zerodha flow with simulated replies.

**Not tested:** real broker accounts, Upstox/Dhan replies, live Kite feed, Claude with a real key, email/Telegram delivery, Windows, Mac, Safari/Firefox, real phones.

Run again:
- `cd backend && pip install -r requirements-dev.txt && python -m pytest tests` (set `TM_TEST_DATABASE_URL` to an empty PostgreSQL database to test it; its tables are dropped)
- `cd frontend && TM_URL=... TM_EMAIL=... TM_PASSWORD=... node e2e/run.mjs` against a test account (needs Playwright; it changes demo data)
