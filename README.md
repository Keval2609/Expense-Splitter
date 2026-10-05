# Expense Splitter

A Splitwise-style backend built with FastAPI, designed to track shared expenses, compute minimum transfers, and maintain a robust financial ledger.

## Getting Started

To run the application locally using Docker:

1. Copy the example environment file:
   ```bash
   cp .env.example .env
   ```
2. Build and start the containers:
   ```bash
   docker compose up -d --build
   ```
3. The API will be available at `http://localhost:8000`. You can verify the service is running by hitting the health checks:
   - `GET /health` (Liveness)
   - `GET /ready` (Readiness, checks DB connection)

## Documentation

- **Entity Relationship Diagram (ERD):** 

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
## System Invariants

These invariants define the core correctness of the financial and authorization logic of the system. They must be maintained at all times and verified through automated tests.

1. **Integer Money Representation**: All monetary values are strictly stored and computed as integer minor units (e.g., cents). Floating-point types are never used for money.
2. **Exact Split Summation**: For every expense, the sum of all participant split amounts must exactly equal the total expense amount (`sum(splits) == amount_minor`).
3. **Append-Only Financial Ledger**: Money-related records (expenses, splits) are never updated or hard-deleted. Any corrections or cancellations must be implemented as compensating reversal transactions.
4. **Zero-Sum Group Balances**: Within any given group, the sum of the net balances of all its members must always equal exactly zero.
5. **Idempotent Expense Creation**: A given combination of `(group_id, idempotency_key)` must always yield exactly one expense record, preventing duplicate charges.
6. **Strict Group Membership**: The payer and every participant involved in an expense must be verified members of the group where the expense is created.
7. **Universal Membership Authorization**: Every API route acting on a group resource must explicitly enforce membership checks for the authenticated user. Skipping this creates an Insecure Direct Object Reference (IDOR) vulnerability.
8. **Deterministic Leftover Cent Allocation**: When dividing an expense causes a fractional remainder, the remainder cents are allocated to participants sorted by their fractional remainder (largest first). In the event of a tiebreak, the cent is awarded to the participant with the lowest `user_id`.

## Design Decisions
- **Aggregate Balances vs Materialized:** We dynamically calculate balances with `UNION ALL` across expenses, splits, and settlements. This avoids race conditions in distributed systems.
- **Bitmask DP Simplification:** Finding the absolute minimum number of transactions is NP-Hard. We use a bitmask DP to exactly solve subsets up to $N \le 16$, falling back to greedy approximations beyond that.

## Benchmarks
- A Locust load test with $10,000$ seeded expenses shows sub-50ms p95 latency on read-heavy balance aggregates due to Postgres covering indexes.
