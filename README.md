# Expense Splitter API

A FastAPI backend for shared expenses, group balances, and debt settlement.

## Features

- JWT authentication and group membership with admin/member roles.
- Equal, exact, percentage, and shares expense splits.
- Expense editing and reversals, settlements, and idempotent request retries.
- Group and pairwise balances, plus debt simplification.
- Authorization, concurrency, and financial invariant tests.

## Tech stack

Python 3.11+ · FastAPI · PostgreSQL 16 · SQLAlchemy · Alembic · uv

## Hosted API

- **Live API:** [expense-splitter-keval.duckdns.org](https://expense-splitter-keval.duckdns.org/)
- **Interactive docs:** [Swagger UI](https://expense-splitter-keval.duckdns.org/docs)

The backend runs on an Ubuntu AWS EC2 server in Sydney (`ap-southeast-2`), with the project cloned from GitHub. Docker Compose runs FastAPI, PostgreSQL 16, and Caddy together. Caddy handles HTTPS and forwards API requests to FastAPI; PostgreSQL stores users, groups, expenses, and settlements in a persistent Docker volume.

Use the hosted Swagger UI at `/docs` to register, log in, authorize with your JWT, and try the group and expense endpoints. `/health` checks that the API is running, while `/ready` checks database access.

## Authentication limits

Login permits 20 attempts per IP per rolling minute, with a maximum of 5 for the same IP/email pair and 15 per email across all IPs. Registration permits 3 attempts per IP per rolling hour. Successful and failed attempts both count; duplicate registrations count too. Configure these limits through `AUTH_LOGIN_IP_LIMIT`, `AUTH_LOGIN_IDENTITY_LIMIT` (IP/email pair), `AUTH_LOGIN_ACCOUNT_LIMIT` (email only), and `AUTH_REGISTER_IP_LIMIT` in `.env`.

Exhausted quotas return `429` with `{"detail":"Too many requests"}` and a `Retry-After` header in seconds. The limiter keeps at most `AUTH_RATE_LIMIT_MAX_KEYS` active buckets (default 10,000). At capacity, requests needing new buckets return `503` with `{"detail":"Authentication temporarily unavailable"}` and `Retry-After: 1`; live quotas are not evicted. Health checks and authenticated endpoints remain available.

Use one API worker: counters are process-local and reset on restart. Add a shared limiter backend before using multiple workers or replicas. Users behind the same public IP share quotas; tune limits if needed. The email-only limit bounds attempts from rotating IPs, but an attacker can exhaust a victim's quota and temporarily block their login. This limits password work; it does not protect against volumetric attacks or oversized request bodies. Trust forwarded client addresses only from your reverse proxy, as described in the deployment guide.

## Quick start

Install [Python 3.11+](https://www.python.org/downloads/), [uv](https://docs.astral.sh/uv/), Git, and Docker with Compose. Run these commands in Bash; in PowerShell, use `Copy-Item .env.example .env` for the copy step.

```bash
git clone https://github.com/Keval2609/Expense-Splitter.git
cd Expense-Splitter
uv sync --locked
cp .env.example .env
docker compose up -d db
```

Edit `.env` for an API running on your host machine:

```dotenv
DATABASE_URL=postgresql://postgres:postgres@localhost:5433/expense_splitter
JWT_SECRET=replace-with-a-random-secret
TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5433/expense_splitter_test
```

Apply migrations and start the API:

```bash
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
```

Open [Swagger UI](http://localhost:8000/docs) to explore the API. The development database is exposed on port `5433`; the API runs on `8000`.

## Development checks

Create a disposable test database once using the development PostgreSQL container:

```bash
docker compose exec db createdb -U postgres expense_splitter_test
```

With `TEST_DATABASE_URL` set in `.env`, run:

```bash
uv run pytest tests/
uv run ruff check .
uv run ruff format --check .
```

Tests migrate and clear the test database. Its URL must differ from `DATABASE_URL` and contain `_test`. GitHub Actions runs these checks on pushes and pull requests to `main`.

## Deployment

The EC2 deployment uses a separate production Compose configuration. Automatic deployment through GitHub Actions is not configured yet.

## Documentation

- [Technical guide](doc/TECHNICAL_GUIDE.md): API behavior, split rules, architecture, schema, configuration, tests, and troubleshooting.
