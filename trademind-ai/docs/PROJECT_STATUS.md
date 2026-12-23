# Project status (24 Dec 2026)

✅ Implemented and tested · 🟡 Credential required · 🔵 Verification pending · 🔴 Blocked

| Feature | Status | Note |
|---|---|---|
| Login, sessions, devices, audit, 2-step login | ✅ | Single owner account |
| Overview, P&L, holdings, XIRR, drawdown, charges | ✅ | FIFO, exact decimals; deposits never count as profit |
| CSV / Excel import: tradebook, holdings, bank, mutual fund, fundamentals | ✅ | Tested on sample layouts, not on your own files |
| NSE end-of-day prices, splits, bonuses, dividends, indices | ✅ | Official NSE files; read from nsearchives.nseindia.com |
| Charts, drawing, replay, compare, 4 layouts | ✅ | D/W/M by default; 1m to 4h need an intraday source |
| Candlestick Academy, patterns, technicals, screener, heatmap | ✅ | Pattern statistics carry survivorship bias |
| Paper trading, strategy builder, backtests | ✅ | Daily bars; next-open fills with charges and slippage |
| Risk, journal, personal finance, calculators, goals | ✅ | |
| F&O tracking: import, open positions, expiry settlement, charges, ban list | ✅ | Checked against real NSE and BSE contract files. Kept apart from equity totals. End-of-day prices |
| SENSEX and BSE indices | ✅ | Official BSE daily file, from April 2025 onwards |
| IPO documents (NSE, SEBI) | ✅ | Company, document and link. Dates and price band are inside the document; no subscription numbers |
| Quarterly results from NSE filings | ✅ | The feed shows only the newest filings, so results published while the app is off can be missed; full ratios still need annual figures |
| Mutual fund overlap and look-through | ✅ | From the AMC's monthly .xlsx that you upload; tested on sample layouts |
| Upgrade of an older database | ✅ | Missing tables and columns are added on start |
| Mutual fund NAV (AMFI), news (NSE, SEBI, RBI, ET, Mint) | ✅ | |
| Assistant, rule-based with calculations | ✅ | Works without any key |
| Assistant, Claude wording | 🟡 | `ANTHROPIC_API_KEY`; never called with a real key |
| INDmoney (INDstocks API): holdings, positions, trades, funds, US stocks | 🟡 | Free API; needs a new token every day. Built from the official docs, tested with simulated replies only |
| Zerodha, Upstox, Dhan, Angel One, Groww (read-only) | 🟡 | Simulated replies only. Angel One's documentation site was unreachable, so its fields follow the official SDK. Groww's API is paid |
| Live prices and intraday candles (INDmoney, free) | 🟡 | Token needed; not run against the real feed |
| Live prices (Kite Connect) | 🟡 | Paid plan and login needed; not run against the real feed |
| Email and Telegram alerts | 🟡 | Off by default; content tested with stand-ins; real delivery not tested |
| PDF contract note import | 🔵 | Works on a sample PDF made in the common layout; not on a real broker note. Scanned PDFs are refused |
| Browser and phone push notifications | 🔵 | Encryption matches the RFC 8291 example and the browser shows the message; delivery through Google/Apple not tested. Needs HTTPS or localhost |
| Annual fundamentals | 🔵 | Needs a file import, or the optional unofficial Yahoo source |
| Intraday and delayed prices (Yahoo, opt-in) | 🔵 | Fetch tested once; unofficial, can stop any time |
| Docker, PostgreSQL, HTTPS (Caddy) | ✅ | Tested on localhost certificate; no public domain yet |
| `start.sh` | ✅ | Fresh copy tested on Linux; not on Mac |
| `start.bat` (Windows) | 🔵 | No Windows machine here |
| Phone web app (install, offline shell) | 🔵 | Layout tested at 360 to 430 px; install not tested on a real phone |
| Currency and commodity portfolio | 🔴 | Not supported; such rows are skipped with a message |
| IPO dates, price band, live subscription | 🔴 | No free official machine-readable source found |

Known limits: XIRR and returns exclude dividends unless you record them as cash. A later dividend announcement of the same type and date with a different amount is treated as a revision (larger kept). Physical delivery of stock F&O arrives as normal equity trades and is not linked to the F&O record.
