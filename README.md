# Expense Splitter API

Expense Splitter is a robust RESTful API designed to manage shared expenses, track group balances, and settle debts efficiently. Similar to popular apps like Splitwise, it allows users to create groups, log expenses with various split rules, and simplify outstanding debts using an exact minimum-transfer solver for small groups (`<= 16` non-zero balances) and a greedy solver for larger groups (`> 16` non-zero balances).

## Table of Contents

- [Key Features](#key-features)
- [Tech Stack](#tech-stack)
- [Prerequisites](#prerequisites)
- [Getting Started](#getting-started)
- [API Overview](#api-overview)
- [Architecture](#architecture)
- [Environment Variables](#environment-variables)
- [Available Scripts](#available-scripts)
- [Testing](#testing)
- [Deployment](#deployment)
- [Troubleshooting](#troubleshooting)

## Key Features

- **User Authentication:** Secure registration and login using JWT tokens.
- **Group Management:** Create groups and add members.
- **Expense Tracking:** Log expenses with exact or equal splits. Includes full support for idempotency to prevent duplicate charges.
- **Settlement Tracking:** Record payments between users to settle debts.
- **Concurrency Safe:** Built-in race condition handling via nested database transactions ensuring balance integrity.
- **Debt Simplification:** Uses an exact minimum-transfer solver (`O(3^n)` subset DP) for `<= 16` non-zero balances and a deterministic greedy solver (`O(n log n)`) for `> 16` non-zero balances, exposing `optimal: true | false` in the API response.

## Tech Stack

- **Language**: Python 3.11+
- **Framework**: FastAPI
- **Database**: PostgreSQL 16
- **ORM**: SQLAlchemy 2.0+
- **Migrations**: Alembic
- **Package Manager**: `uv`
- **Testing**: Pytest, Hypothesis (Property-based), Locust (Load testing)
- **Deployment**: Docker & Docker Compose

---

## Prerequisites

- [Python 3.11+](https://www.python.org/downloads/)
- [uv](https://docs.astral.sh/uv/) (Fast Python package installer and resolver)
- PostgreSQL 15+ (or Docker for local database)
- Git

---

## Getting Started

### 1. Clone the Repository

```bash
git clone https://github.com/Keval2609/Expense-Splitter.git
cd Expense-Splitter
```

### 2. Install Dependencies

This project uses `uv` for fast dependency management. To install the dependencies and setup the virtual environment:

```bash
uv sync
```

### 3. Environment Setup

Copy the example environment file:

```bash
cp .env.example .env
```

Configure the following variables in your `.env` file:

| Variable       | Description                  | Example                                              |
| -------------- | ---------------------------- | ---------------------------------------------------- |
| `DATABASE_URL` | PostgreSQL connection string | `postgresql://postgres:postgres@localhost:5433/expense_splitter` |
| `JWT_SECRET`   | Secret key for JWT signing   | `your_super_secret_key_here`                         |
| `TEST_DATABASE_URL` | Dedicated disposable database for pytest | `postgresql://postgres:postgres@localhost:5433/expense_splitter_test` |

### 4. Database Setup

**Option A: Using Docker (Recommended for Local Dev)**

Start the PostgreSQL database using Docker Compose:

```bash
docker-compose up -d db
```
*(Note: The provided `docker-compose.yml` maps PostgreSQL to port `5433` on your host machine to avoid conflicts).*

**Option B: Using Local PostgreSQL**

Ensure you have a local PostgreSQL instance running and update the `DATABASE_URL` in `.env` to match your local setup.

**Run Migrations:**

Apply the database schema using Alembic:

```bash
uv run alembic upgrade head
```

### 5. Start Development Server

Run the FastAPI development server with hot-reload:

```bash
uv run fastapi dev app/main.py
```

Or using standard uvicorn:

```bash
uv run uvicorn app.main:app --reload --port 8000
```

Open your browser and navigate to:
- **API Base:** [http://localhost:8000](http://localhost:8000)
- **Interactive Docs (Swagger UI):** [http://localhost:8000/docs](http://localhost:8000/docs)

---

## API Overview

### Core Endpoints

| Area | Method | Endpoint |
| --- | --- | --- |
| Auth & Users | `POST` | `/api/users/register` |
| Auth & Users | `POST` | `/api/users/login` |
| Auth & Users | `GET` | `/api/users/me` |
| Auth & Users | `PATCH` | `/api/users/me` |
| Auth & Users | `GET` | `/api/users/me/transactions` |
| Groups | `POST` | `/api/groups` |
| Groups | `GET` | `/api/groups` |
| Groups | `GET` | `/api/groups/{group_id}` |
| Groups | `POST` | `/api/groups/{group_id}/members` |
| Expenses | `GET` | `/api/groups/{group_id}/expenses` |
| Expenses | `POST` | `/api/groups/{group_id}/expenses` |
| Expenses | `PUT` | `/api/groups/{group_id}/expenses/{expense_id}` |
| Expenses | `DELETE` | `/api/groups/{group_id}/expenses/{expense_id}` |
| Settlements | `POST` | `/api/groups/{group_id}/settlements` |
| Settlements | `GET` | `/api/groups/{group_id}/settlements` |
| Balances | `GET` | `/api/groups/{group_id}/balances` |
| Balances | `GET` | `/api/groups/{group_id}/balances/pairwise` |
| Simplify | `GET` | `/api/groups/{group_id}/simplify` |

Request validation returns **422** when a member request supplies neither or both of `user_id` and `email`. Supply exactly one selector. Expense creation and editing also return **422** when `spec` has the wrong shape: `equal` requires a list of participant IDs; `exact`, `percentage`, and `shares` require an object mapping participant IDs to values. Split totals and group membership remain validated by the expense service.

### Typical Flow

1. Register/login and store the JWT access token.
2. Create a group and add members.
3. Add expenses (send `Idempotency-Key` in the header).
4. Read balances and simplification suggestions.
5. Record settlements and recheck balances.

---

## Architecture

### Directory Structure

```text
├── app/
│   ├── api/          # FastAPI routers and endpoints
│   │   └── endpoints/# Route handlers (expenses, groups, users, etc.)
│   ├── models/       # SQLAlchemy ORM models
│   ├── schemas/      # Pydantic models for request/response validation
│   ├── services/     # Core business logic (auth, simplify engine)
│   ├── core/         # Configuration and settings
│   ├── db.py         # Database connection and session management
│   ├── errors.py     # Custom exception handlers
│   └── main.py       # FastAPI application factory
├── tests/
│   ├── unit/         # Unit tests (auth, schemas, split engine)
│   ├── integration/  # API integration tests
│   └── property/     # Property-based tests using Hypothesis
├── alembic/          # Database migration scripts
├── load_tests/       # Locust load testing scripts
├── Dockerfile        # Container definition
├── docker-compose.yml# Multi-container local orchestration
└── pyproject.toml    # Project metadata and dependencies
```

### Request Lifecycle

1. Request hits FastAPI router (`app/main.py` -> `app/api/endpoints/`).
2. Pydantic validates the request body against definitions in `app/schemas/`.
3. Dependency injection provides the database session (`Depends(get_db)`) and authenticated user (`Depends(get_current_user)`).
4. Business logic executes, often interacting with SQLAlchemy models in `app/models/`.
5. For expenses and settlements, an `Idempotency-Key` header prevents duplicate processing.
6. The database session is committed and the response is serialized back to JSON.

### Database Schema

```mermaid
erDiagram
    users {
        int id PK
        string email UK
        string hashed_password
        string display_name
        datetime created_at
    }

    groups {
        int id PK
        string name
        int created_by_id FK
        datetime created_at
    }

    group_members {
        int group_id FK
        int user_id FK
        datetime joined_at
    }

    expenses {
        int id PK
        int group_id FK
        int payer_id FK
        int amount_minor
        string description
        string idempotency_key UK
        datetime created_at
    }

    expense_splits {
        int id PK
        int expense_id FK
        int user_id FK
        int amount_minor
        boolean is_payer
    }

    settlements {
        int id PK
        int group_id FK
        int from_user_id FK
        int to_user_id FK
        int amount_minor
        string idempotency_key UK
        datetime created_at
    }

    users ||--o{ groups : creates
    users ||--o{ group_members : belongs_to
    groups ||--o{ group_members : has_members
    users ||--o{ expenses : pays
    groups ||--o{ expenses : has_expenses
    expenses ||--o{ expense_splits : has_splits
    users ||--o{ expense_splits : involves
    groups ||--o{ settlements : has_settlements
    users ||--o{ settlements : sends
    users ||--o{ settlements : receives
```

---

## Environment Variables

### Required

| Variable       | Description                                  | How to Get                               |
| -------------- | -------------------------------------------- | ---------------------------------------- |
| `DATABASE_URL` | PostgreSQL connection string                 | Your database provider/local setup       |
| `JWT_SECRET`   | Secret used to sign authentication tokens    | Generate a secure random string          |

---

## Available Scripts

| Command                               | Description                                         |
| ------------------------------------- | --------------------------------------------------- |
| `uv run fastapi dev app/main.py`      | Start development server                            |
| `uv run alembic upgrade head`         | Run pending database migrations                     |
| `uv run alembic downgrade -1`         | Rollback last migration                             |
| `uv run alembic revision --autogenerate` | Create a new database migration                  |
| `uv run pytest tests/`                | Run test suite                                      |
| `uv run ruff check .`                 | Run Python linter                                   |
| `uv run ruff format .`                | Run Python code formatter                           |
| `uv run locust -f load_tests/...`     | Run load testing                                    |

---

## Testing

The project uses `pytest` for the testing framework, including robust integration tests, property-based tests via `hypothesis`, and concurrency simulations.

### Running Tests

Create a dedicated `expense_splitter_test` database and set `TEST_DATABASE_URL`. The test suite refuses to run against the development database and truncates the test database between tests.

```bash
# Run all tests
uv run pytest tests/

# Run a specific test file
uv run pytest tests/integration/test_expenses_edit_delete.py

# Run tests matching a pattern
uv run pytest -k "test_balances"

# Run tests with stdout output
uv run pytest -s
```

### Test Structure

```text
tests/
├── conftest.py       # Shared pytest fixtures (DB sessions, test clients, auth)
├── integration/      # End-to-end API tests (balances, concurrency)
├── property/         # Hypothesis tests validating edge cases of the split engine
└── unit/             # Isolated function tests
```

---

## Deployment

### Docker (Recommended)

The easiest way to deploy the API is via Docker. 

**Build and Run:**

```bash
# Build image
docker build -t expense-splitter .

# Run with environment variables
docker run -p 8000:8000 \
  -e DATABASE_URL=postgresql://user:password@host:5432/dbname \
  -e JWT_SECRET=your_production_secret \
  expense-splitter
```

### Docker Compose

For a complete stack (API + Database):

```bash
docker-compose up -d --build
```
This will spin up both the PostgreSQL database and the FastAPI application, automatically connecting them via the Docker network.

---

## Troubleshooting

### Database Connection Issues

**Error:** `psycopg.OperationalError: connection to server at "localhost" failed`

**Solution:**
1. Verify PostgreSQL is running: `docker ps`
2. Check `DATABASE_URL` format and port. If using `docker-compose`, the local exposed port is `5433` (e.g., `postgresql://postgres:postgres@localhost:5433/expense_splitter`).
3. Ensure the database actually exists.

### Pending Migrations

**Error:** `sqlalchemy.exc.ProgrammingError: relation "users" does not exist`

**Solution:**
You need to run the database migrations:
```bash
uv run alembic upgrade head
```

### Alembic Autogenerate Issues

**Error:** Alembic is not detecting schema changes.

**Solution:**
Ensure your new SQLAlchemy models are imported in `alembic/env.py` under the `target_metadata` configuration so Alembic knows they exist.

### Missing Dependencies

**Error:** `ModuleNotFoundError: No module named 'fastapi'`

**Solution:**
Ensure you are running commands within the `uv` environment:
```bash
uv sync
uv run <command>
```
