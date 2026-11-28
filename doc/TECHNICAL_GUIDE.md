# Expense Splitter Technical Guide

[Project overview](../README.md) · [AWS deployment guide](AWS_DEPLOYMENT_GUIDE.md)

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
| Monitoring | `GET` | `/health` |
| Monitoring | `GET` | `/ready` |

### Validation and split rules

Request validation returns **422** when a member request supplies neither or both of `user_id` and `email`. Supply exactly one selector. Expense creation and editing also return **422** when `spec` has the wrong shape: `equal` requires a list of participant IDs; `exact`, `percentage`, and `shares` require an object mapping participant IDs to values. Split totals and group membership remain validated by the expense service.

Amounts use integer minor currency units (for example, `1050` means 10.50 in a currency with two decimal places). Expense and settlement amounts must be between `1` and `1_000_000_000` inclusive.

| `split_type` | Example `spec` | Rules |
| --- | --- | --- |
| `equal` | `[1, 2]` | Nonempty list with no duplicate participant IDs |
| `exact` | `{"1": 400, "2": 600}` | Nonnegative integer amounts summing to `amount_minor` |
| `percentage` | `{"1": 4000, "2": 6000}` | Nonnegative integer basis points summing to `10000` (100%) |
| `shares` | `{"1": 1, "2": 2}` | Positive integer weights |

Proportional splits use integer arithmetic and the largest remainder method. Equal remainders are resolved by ascending user ID, so allocations are deterministic and sum to the total.

Group names and display names are limited to 1–100 characters, expense descriptions to 1–500, and passwords to 1–256. Member roles accept only `admin` or `member`. Registration emails are trimmed and lowercased; duplicate registrations, including concurrent attempts, return **400**. Invalid or malformed authentication token subjects return **401**.

### Balances and simplification

`GET /api/groups/{group_id}/balances/pairwise` returns entries with `user_id`, `other_user_id`, and `net_amount_minor`. A positive amount means `other_user_id` owes `user_id`; a negative amount means `user_id` owes `other_user_id`. The response includes both directions and zero balances. Supply `?user_id=1` to restrict entries to one user's perspective. The caller must belong to the group.

For example, if user 2 owes user 1 `500`, the entry from user 1's perspective has `net_amount_minor: 500`; the reverse entry has `-500`. Settlements and expense reversals adjust these direct debts. Simplification returns `method`, `optimal`, and `transfers`; `optimal` is `true` for the exact solver and `false` for the greedy solver.

### Errors and idempotency

Application errors raised as `SplitterError` return `code`, `message`, `detail` (the same text as `message`), and `details` (an object). Examples include `NOT_GROUP_MEMBER` and `GROUP_ADMIN_REQUIRED` (**403**), and `IDEMPOTENCY_KEY_REUSED` (**409**). Authentication and other FastAPI HTTP errors use `detail`; request validation errors use FastAPI's **422** response format.

For idempotent expense and settlement creation, retry the same request with the same `Idempotency-Key` to receive the existing record with **200**. Reusing that key with a different payload returns **409**.

### Health and readiness

`GET /health` returns **200** with `{"status":"ok"}`. `GET /ready` checks database access and returns **200** with `{"status":"ready"}` on success, or **503** with `{"status":"unready"}` when the database query fails. Database exception details are logged on the server and omitted from the readiness response.

### Typical Flow

1. Register/login and store the JWT access token.
2. Create a group and add members.
3. Add expenses (send `Idempotency-Key` in the header).
4. Read balances and simplification suggestions.
5. Record settlements and recheck balances.

## Architecture

### Directory Structure

```text
├── app/
│   ├── api/          # FastAPI routers and endpoints
│   │   └── endpoints/# Route handlers (expenses, groups, users, etc.)
│   ├── models/       # SQLAlchemy ORM models
│   ├── schemas/      # Pydantic models for request/response validation
│   ├── services/     # Auth, expenses, settlements, balances, and idempotency
│   ├── split_engine/ # Split allocation rules and input validation
│   ├── config.py     # Environment settings and JWT secret validation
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
4. Expense and settlement routers delegate business logic to `app/services/expense_service.py` and `app/services/settlement_service.py`, which interact with SQLAlchemy models in `app/models/`.
5. For expenses and settlements, an `Idempotency-Key` header prevents duplicate processing.
6. The database session is committed and the response is serialized back to JSON.

### Database Schema

Expense idempotency keys are unique within a group and operation scope; settlement keys are unique within a group and sender.

```mermaid
erDiagram
    users {
        BIGINT id PK
        CITEXT email UK
        TEXT password_hash
        TEXT display_name
        TIMESTAMPTZ created_at
    }
    groups {
        BIGINT id PK
        TEXT name
        BIGINT created_by FK
        TIMESTAMPTZ created_at
    }
    group_members {
        BIGINT group_id PK,FK
        BIGINT user_id PK,FK
        TEXT role
        TIMESTAMPTZ joined_at
    }
    expenses {
        BIGINT id PK
        BIGINT group_id FK
        BIGINT payer_id FK
        BIGINT amount_minor
        TEXT kind
        TEXT split_type
        TEXT description
        BIGINT reverses_id FK,UK
        TEXT idempotency_key
        TEXT idempotency_scope
        TEXT request_hash
        BIGINT created_by FK
        TIMESTAMPTZ created_at
    }
    expense_splits {
        BIGINT expense_id PK,FK
        BIGINT user_id PK,FK
        BIGINT share_minor
    }
    settlements {
        BIGINT id PK
        BIGINT group_id FK
        BIGINT from_user FK
        BIGINT to_user FK
        BIGINT amount_minor
        TEXT idempotency_key
        TEXT request_hash
        TIMESTAMPTZ created_at
    }

    users ||--o{ groups : "creates"
    users ||--o{ group_members : "is_part_of"
    groups ||--o{ group_members : "has"
    users ||--o{ expenses : "pays"
    users ||--o{ expenses : "creates"
    groups ||--o{ expenses : "contains"
    expenses ||--o| expenses : "reverses"
    expenses ||--o{ expense_splits : "has"
    users ||--o{ expense_splits : "owes"
    groups ||--o{ settlements : "contains"
    users ||--o{ settlements : "sends"
    users ||--o{ settlements : "receives"
```

## Environment Variables

### Required

| Variable       | Description                                  | How to Get                               |
| -------------- | -------------------------------------------- | ---------------------------------------- |
| `DATABASE_URL` | PostgreSQL connection string                 | Your database provider/local setup       |
| `JWT_SECRET`   | Secret used to sign authentication tokens    | Generate a secure random string          |

### Optional and test settings

| Variable | Description | Default |
| --- | --- | --- |
| `ENVIRONMENT` | Set to `production` on EC2; the default JWT secret `secret` is rejected outside `development` and `testing` | `development` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT access token lifetime in minutes | `30` |
| `TEST_DATABASE_URL` | Required for pytest; must differ from `DATABASE_URL` and contain `_test` | Unset |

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

## Testing

The project uses `pytest` for the testing framework, including robust integration tests, property-based tests via `hypothesis`, and concurrency simulations.

### Running Tests

Create a dedicated `expense_splitter_test` database and set `TEST_DATABASE_URL`. Its URL must differ from `DATABASE_URL` and contain `_test`. The test suite applies migrations automatically and truncates the test database between tests. Use only a disposable database.

Coverage includes group authorization, concurrent duplicate registration and expense creation, atomic group creation, idempotency replay/conflicts, request validation, pairwise balances, and financial invariants such as zero-sum group balances and settlement conservation. GitHub Actions runs linting, format checks, migrations, and pytest on pushes and pull requests to `main` using PostgreSQL 16 with distinct application and test database URLs.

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
