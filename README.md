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

The EC2 deployment uses a separate production Compose configuration. Follow the [AWS deployment guide](doc/AWS_DEPLOYMENT_GUIDE.md) for setup, version updates, backups, migrations, and recovery. Automatic deployment through GitHub Actions is not configured yet.

## Documentation

- [Technical guide](doc/TECHNICAL_GUIDE.md): API behavior, split rules, architecture, schema, configuration, tests, and troubleshooting.
- [AWS deployment guide](doc/AWS_DEPLOYMENT_GUIDE.md): production setup and operations.
