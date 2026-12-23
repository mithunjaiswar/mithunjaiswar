# Project status (24 Dec 2026)

✅ Implemented and tested · 🟡 Credential required · 🔵 Verification pending · 🔴 Blocked

| Feature | Status | Note |
|---|---|---|
| Login, sessions, devices, audit, 2-step login | ✅ | Single owner account |
| Overview, P&L, holdings, XIRR, drawdown, charges | ✅ | FIFO, exact decimals; deposits never count as profit |
| CSV / Excel import: tradebook, holdings, bank, mutual fund, fundamentals | ✅ | Tested on sample layouts, not on your own files. PDF contract notes are not supported |
| NSE end-of-day prices, splits, bonuses, dividends, indices | ✅ | Official NSE files; read from nsearchives.nseindia.com |
| Charts, drawing, replay, compare, 4 layouts | ✅ | D/W/M by default; 1m to 4h need an intraday source |
| Candlestick Academy, patterns, technicals, screener, heatmap | ✅ | Pattern statistics carry survivorship bias |
| Paper trading, strategy builder, backtests | ✅ | Daily bars; next-open fills with charges and slippage |
| Risk, journal, personal finance, calculators, goals | ✅ | |
| Mutual fund NAV (AMFI), news (NSE, SEBI, RBI, ET, Mint) | ✅ | No fund-overlap analysis |
| Assistant, rule-based with calculations | ✅ | Works without any key |
| Assistant, Claude wording | 🟡 | `ANTHROPIC_API_KEY`; never called with a real key |
| Zerodha, Upstox, Dhan (read-only) | 🟡 | Zerodha tested with simulated replies only; Upstox and Dhan not tested |
| Live prices (Kite Connect) | 🟡 | Paid plan and login needed; not run against the real feed |
| Email and Telegram alerts | 🟡 | Off by default; delivery not tested |
| Fundamentals | 🔵 | Needs a file import, or the optional unofficial Yahoo source |
| Intraday and delayed prices (Yahoo, opt-in) | 🔵 | Fetch tested once; unofficial, can stop any time |
| Docker, PostgreSQL, HTTPS (Caddy) | ✅ | Tested on localhost certificate; no public domain yet |
| `start.sh` | ✅ | Fresh copy tested on Linux; not on Mac |
| `start.bat` (Windows) | 🔵 | No Windows machine here |
| Phone web app (install, offline shell) | 🔵 | Layout tested at 360 to 430 px; install not tested on a real phone |
| Web push notifications | 🔴 | Not built |
| Angel One, Groww direct connection | 🔴 | Angel docs were unreachable; Groww API is paid. Use CSV |
| SENSEX feed, open/upcoming IPO feed | 🔴 | No free official machine-readable source found. IPOs you applied to are tracked by hand |
| F&O, currency, commodity portfolio | 🔴 | Not supported; such rows are skipped with a message |

Known limits: XIRR and returns exclude dividends unless you record them as cash. A later dividend announcement of the same type and date with a different amount is treated as a revision (larger kept). Database tables are created automatically, but there is no migration tool for future schema changes yet.
