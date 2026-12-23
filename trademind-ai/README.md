# TradeMind AI

Private trading, investment and personal-finance dashboard for Indian markets. It is read-only: the app cannot place an order.

| Start | Command |
|---|---|
| Mac / Linux | `./start.sh` |
| Windows | double-click `start.bat` |
| Docker + PostgreSQL | `cp .env.example .env`, set `POSTGRES_PASSWORD`, then `docker compose up -d --build` |

Open http://localhost:8000. Guide in simple Hinglish: [docs/USER_GUIDE.md](docs/USER_GUIDE.md). Real status of each feature: [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

![Overview, demo mode](docs/screenshots/overview.jpg)
