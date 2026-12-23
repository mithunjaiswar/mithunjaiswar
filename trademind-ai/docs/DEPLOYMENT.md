# Deployment

**This computer:** `./start.sh` or `start.bat`. Listens on 127.0.0.1 only.

**Docker + PostgreSQL**
1. `cp .env.example .env` and set `POSTGRES_PASSWORD` (letters and digits).
2. `docker compose up -d --build`, then open http://localhost:8000
3. Setup code: `docker compose logs app | grep "setup code"`

**Own domain with HTTPS** (owner's decision; nothing has been deployed)
1. Point the domain to the server. Open ports 80 and 443 only.
2. In `.env`: `TM_DOMAIN=your.domain`, `TM_PUBLIC_URL=https://your.domain`, `TM_COOKIE_SECURE=1`, `TM_ALLOWED_HOSTS=your.domain,localhost,127.0.0.1`
3. `docker compose --profile https up -d --build`
4. Create the account at once and turn on 2-step login.

Broker redirect URL: `<TM_PUBLIC_URL>/api/brokers/callback`

**Backup:** Settings → Backup (encrypted). For the whole database: `docker compose exec db pg_dump -U trademind trademind > backup.sql`. Also keep a safe copy of `secret.key` from the data folder; without it, saved broker keys cannot be read.

**Size:** the app used about 1.2 GB RAM while downloading 3 years of data, so use 4 GB with PostgreSQL.

## Monthly cost (estimate, 1 USD ≈ Rs 92)
| Setup | Rs / month |
|---|---|
| Own computer, end-of-day data | 0 |
| + Kite Connect live data | about 500 |
| + VPS, 2 vCPU / 4 GB in India | about 500 to 3,500, by provider |
| + Claude wording, 300 questions | about 450 (assumes 1,500 input and 500 output tokens each at $4 / $20 per million) |

Check current prices before buying.

## Credentials you may add (none are needed to start)
INDmoney access token (daily) · Angel One API key · Groww access token · Zerodha API key and secret · Upstox API key and secret · Dhan client ID and token · `ANTHROPIC_API_KEY` · SMTP details · `TELEGRAM_BOT_TOKEN` · domain and server
