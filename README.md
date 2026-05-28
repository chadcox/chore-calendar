# Family Chore Calendar

[![CI](https://github.com/your-org/chore-calendar/actions/workflows/ci.yml/badge.svg)](https://github.com/your-org/chore-calendar/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

A self-hosted chore tracker for families. Assign tasks, track streaks, earn points, and rotate recurring chores automatically. Runs on a Raspberry Pi or any server — mount a tablet on the fridge and give every family member their own login.

![Month view showing chores assigned across the family](static/readme1.png)

## Features

- **Day / Week / Month views** — tap Today for a fridge-friendly daily view
- **Recurring chores** — daily, weekly, monthly, or one-time
- **Rotation** — automatically cycles recurring chores through assignees in order
- **Per-person accounts** — each family member logs in separately
- **Points & leaderboard** — assign 1–10 points per chore, track rankings over 7/30/90 days
- **Streaks** — completion history and streaks on the stats screen
- **Skip dates** — skip individual occurrences for vacations or sick days
- **Mobile-friendly** — responsive layout works on phone or tablet
- **No external dependencies** — SQLite, no cloud, no telemetry

## Quick Start (Docker)

```bash
# 1. Copy the env template
cp .env.example .env

# 2. Set your values — minimum required for production:
#    CHORE_APP_NAME=Smith Family Chores
#    CHORE_AUTH_PASSWORD=your-strong-password
#    CHORE_SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")

# 3. Create the data directory (must be owned by you before first run)
mkdir -p data

# 4. Start
docker compose up -d
```

Open **http://localhost:8080** and sign in with `family` / the password you set.

Data is persisted in `./data/chores.db` via the volume mount.

> **Note:** The `data/` directory must exist and be owned by your user before the first `docker compose up`. If Docker creates it automatically it will be owned by root, and the container's non-root `appuser` will fail to open the database. If this happens, run `docker compose down && rm -rf data && mkdir -p data && docker compose up -d`.

## Quick Start (Python)

**Prerequisites:** Python 3.11 or 3.12

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env — set CHORE_AUTH_PASSWORD and CHORE_SECRET_KEY at minimum

./rundev.sh   # dev server with auto-reload on http://localhost:8080
```

## Configuration

All configuration is via environment variables. Copy `.env.example` to `.env` and edit:

| Variable | Default | Required | Description |
|---|---|---|---|
| `CHORE_APP_NAME` | `Family Chore Calendar` | No | App name shown in browser and header |
| `CHORE_SECRET_KEY` | dev placeholder | **Yes (prod)** | Session signing key — generate with `secrets.token_hex(32)` |
| `CHORE_AUTH_USER` | `family` | No | Admin username |
| `CHORE_AUTH_PASSWORD` | `changeme` | **Yes (prod)** | Admin password |
| `CHORE_HOST` | `0.0.0.0` | No | Bind address |
| `CHORE_PORT` | `8080` | No | Port |
| `CHORE_WORKERS` | `1` | No | Uvicorn worker count |
| `CHORE_LOG_LEVEL` | `info` | No | Log level (`debug`, `info`, `warning`, `error`) |
| `CHORE_DB_PATH` | `./chores.db` | No | SQLite database file path |
| `CHORE_DEFAULT_USER_PASSWORD` | `changeme` | No | Initial password for seeded person accounts |

## Default Accounts

On a fresh database, four default people are created — **Mom**, **Dad**, **Kid1**, **Kid2** — each with a login (`mom`, `dad`, `kid1`, `kid2`) using `CHORE_DEFAULT_USER_PASSWORD`.

Sign in as the admin (`CHORE_AUTH_USER`) to manage people, reset passwords, and add your own family members.

## Self-Hosting (systemd)

The [`deploy/`](deploy/) directory contains a systemd service template and an env file example for running the app as a persistent service on Linux.

```bash
# Basic setup (adjust paths and user in the service file first)
sudo cp deploy/chore-calendar.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now chore-calendar
```

## Development

```bash
./rundev.sh      # auto-reload on file changes
./runprod.sh     # production-mode uvicorn (no reload)
```

## Testing

```bash
python -m unittest discover -s tests -v
```

Tests use a temporary SQLite database spun up per test class — no mocks, no fixtures to maintain.

CI runs the full suite against Python 3.11 and 3.12 on every push and pull request.

## Project Structure

```
chore-calendar/
├── main.py           # FastAPI app, routes, middleware
├── models.py         # Data access (people, chores, stats)
├── recurrence.py     # Occurrence calculation engine
├── accounts.py       # Account auth and password management
├── auth.py           # Session helpers
├── database.py       # SQLite init and migrations
├── schema.sql        # Table definitions
├── rundev.sh         # Dev server (auto-reload)
├── runprod.sh        # Production server
├── Dockerfile
├── docker-compose.yml
├── static/
│   ├── index.html    # Main SPA
│   ├── app.js        # Vanilla JS frontend
│   ├── login.html
│   ├── login.js
│   └── styles.css
├── tests/
│   └── test_api.py
└── deploy/
    ├── chore-calendar.service   # systemd unit template
    └── chore-calendar.env.example
```

## API

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| GET | `/api/config` | Public | App name and version |
| POST | `/api/auth/login` | Public | Sign in |
| POST | `/api/auth/logout` | Session | Sign out |
| GET | `/api/auth/me` | Session | Current user info |
| GET | `/api/people` | Session | List people |
| POST | `/api/people` | Admin | Create person + login account |
| PUT | `/api/people/{id}` | Admin | Update person |
| POST | `/api/people/{id}/reset-password` | Admin | Reset person's password |
| DELETE | `/api/people/{id}` | Admin | Delete person |
| GET | `/api/chores?month=YYYY-MM` | Session | List chores for month |
| POST | `/api/chores` | Session | Create chore |
| PUT | `/api/chores/{id}` | Session | Update chore |
| DELETE | `/api/chores/{id}` | Session | Delete chore |
| PATCH | `/api/chores/{id}/complete` | Session | Toggle completion for a date |
| PATCH | `/api/chores/{id}/skip` | Session | Toggle skip for a date |
| GET | `/api/stats?range=30` | Session | Completion stats (7–365 days) |

FastAPI auto-generates interactive docs at `/docs` (dev mode).

## Tech Stack

- **Backend:** FastAPI + Uvicorn, Python 3.11+
- **Database:** SQLite (stdlib `sqlite3`) — single file, no server
- **Sessions:** `itsdangerous` signed cookies via Starlette `SessionMiddleware`
- **Frontend:** Vanilla JS + HTML5 + CSS3 — no framework, no build step
- **Recurrence:** Pure-Python server-side occurrence calculation

## License

MIT — see [LICENSE](LICENSE).
