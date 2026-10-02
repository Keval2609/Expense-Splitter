# PRD: Expense Splitter API

Status: Draft v1
Timeline: 12 build days plus 3 buffer days at 3-4 focused hours per day
Owner: Keval

---

## 1. Summary

A Splitwise-style backend. Groups record shared expenses. The system tracks who owes whom. It computes the minimum practical set of transfers to settle up.

This is a backend-only project. The value is correctness, not features.

Three engineering problems define it:

1. Exact money arithmetic. No lost or invented paise.
2. Debt simplification. Greedy and exact (bitmask DP) solvers.
3. Concurrency safety. Idempotent writes and a ledger that stays zero-sum under parallel load.

## 2. Goals and Non-Goals

### Goals

- G1. Every split is exact. Shares always sum to the expense total.
- G2. Net balances in a group always sum to zero.
- G3. Money rows are append-only. Edits and deletes use reversals.
- G4. Retried requests never create duplicate expenses.
- G5. Balance queries stay fast at 10k expenses per group.
- G6. Every claim in the README is backed by a test or a benchmark.

### Non-Goals (v1)

- Frontend or mobile app.
- Real payments or UPI integration.
- Notifications, email, or push.
- Receipt images or OCR.
- Multi-currency (stretch only).
- Redis, Kafka, or any message broker.
- Async SQLAlchemy.

## 3. Users and Scenarios

| Persona | Need |
|---|---|
| Group member | Add expenses, see what I owe or am owed |
| Group admin | Manage members, view settlement plan |
| Recruiter or interviewer | Read the README and verify engineering depth |

Core scenarios:

- S1. Four friends on a trip. One pays for dinner. Split equally.
- S2. One pays rent. Split by percentage.
- S3. A user mis-types an amount. They edit it. Balances correct themselves.
- S4. Mobile client retries a request after a timeout. No duplicate is created.
- S5. Group wants fewest transfers to settle. System returns a plan.

## 4. Tech Stack

| Layer | Choice | Reason |
|---|---|---|
| Language | Python 3.12 | Existing skill |
| Framework | FastAPI | Existing skill |
| ORM | SQLAlchemy 2.0, sync | Correctness lives in Postgres |
| Driver | psycopg 3 | Current, maintained |
| DB | PostgreSQL 16 | Transactions, constraints, `NUMERIC`-safe |
| Migrations | Alembic | Existing skill |
| Validation | Pydantic v2 | Native to FastAPI |
| Auth | JWT, argon2 hashing | Standard |
| Tests | pytest, Hypothesis | Property-based invariants |
| Load test | Locust | Python-native |
| Packaging | Docker, Docker Compose | Reproducible run |
| CI | GitHub Actions | Lint, test, migration check |
| Lint | ruff, mypy | Fast feedback |

## 5. Domain Rules and Invariants

These are the source of truth. Tests map directly to them.

| ID | Invariant |
|---|---|
| I1 | Money is stored as `BIGINT` paise. No floats anywhere. |
| I2 | For every expense, `SUM(share_minor) = amount_minor`. |
| I3 | For every group, `SUM(net_balance) = 0`. |
| I4 | Money rows are never updated or deleted. |
| I5 | An expense can be reversed at most once. |
| I6 | Payer and all split participants are group members. |
| I7 | A member with non-zero balance cannot leave the group. |
| I8 | The same `(group, idempotency_key)` yields exactly one expense. |
| I9 | Applying the simplified transfers makes every balance zero. |
| I10 | Simplified transfer count is at most `n - 1` for `n` non-zero users. |

## 6. Data Model

### Tables

**users**

| Column | Type | Notes |
|---|---|---|
| id | BIGSERIAL PK | |
| email | CITEXT UNIQUE NOT NULL | |
| password_hash | TEXT NOT NULL | argon2 |
| display_name | TEXT NOT NULL | |
| created_at | TIMESTAMPTZ | default now() |

**groups**

| Column | Type | Notes |
|---|---|---|
| id | BIGSERIAL PK | |
| name | TEXT NOT NULL | |
| created_by | BIGINT FK users | |
| created_at | TIMESTAMPTZ | |

**group_members**

| Column | Type | Notes |
|---|---|---|
| group_id | BIGINT FK | |
| user_id | BIGINT FK | |
| role | TEXT | `admin` or `member` |
| joined_at | TIMESTAMPTZ | |
| PK | (group_id, user_id) | |

**expenses**

| Column | Type | Notes |
|---|---|---|
| id | BIGSERIAL PK | |
| group_id | BIGINT FK | |
| payer_id | BIGINT FK | |
| amount_minor | BIGINT NOT NULL | CHECK > 0 |
| kind | TEXT NOT NULL | `expense` or `reversal` |
| split_type | TEXT NOT NULL | `equal`, `exact`, `percentage`, `shares` |
| description | TEXT | |
| reverses_id | BIGINT FK expenses NULL | UNIQUE, set only when kind is `reversal` |
| idempotency_key | TEXT NOT NULL | |
| request_hash | TEXT NOT NULL | SHA-256 of normalized payload |
| created_by | BIGINT FK users | |
| created_at | TIMESTAMPTZ | |

Constraints:

- `UNIQUE (group_id, idempotency_key)`
- `UNIQUE (reverses_id)`
- `CHECK ((kind = 'reversal') = (reverses_id IS NOT NULL))`

**expense_splits**

| Column | Type | Notes |
|---|---|---|
| expense_id | BIGINT FK | |
| user_id | BIGINT FK | |
| share_minor | BIGINT NOT NULL | CHECK >= 0 |
| PK | (expense_id, user_id) | |

**settlements**

| Column | Type | Notes |
|---|---|---|
| id | BIGSERIAL PK | |
| group_id | BIGINT FK | |
| from_user | BIGINT FK | The payer of the settlement |
| to_user | BIGINT FK | The receiver |
| amount_minor | BIGINT NOT NULL | CHECK > 0 |
| idempotency_key | TEXT NOT NULL | UNIQUE with group_id |
| created_at | TIMESTAMPTZ | |

Constraint: `CHECK (from_user <> to_user)`

### Indexes

- `expenses (group_id, created_at DESC)`
- `expense_splits (user_id)`
- `settlements (group_id)`
- Covering candidate for balances: `expenses (group_id) INCLUDE (payer_id, amount_minor, kind)`

### Design decisions

- [Likely] No stored balance column. Balances derive from the ledger.
- [Certain] Reversal rows copy the original splits with the same shares. The `kind` column flips the sign at query time.
- [Likely] `deleted_at` is not used. Reversal replaces it.

## 7. Split Engine Specification

Pure functions. No DB access. Fully unit and property tested.

### Inputs per type

| Type | Input | Validation |
|---|---|---|
| equal | participant ids | at least 1, no duplicates |
| exact | id to amount map | amounts sum to total |
| percentage | id to basis points map | basis points sum to 10000 |
| shares | id to positive integer weight | all weights > 0 |

### Algorithm (largest remainder method)

For `equal`, `percentage`, and `shares`, reduce to weights `w_i` with `W = sum(w_i)`.

1. `base_i = floor(total * w_i / W)` using integer arithmetic.
2. `remainder_i = (total * w_i) mod W`.
3. `leftover = total - sum(base_i)`.
4. Sort users by `remainder_i` descending, ties by `user_id` ascending.
5. Give one extra paisa to the first `leftover` users.

Properties:

- Output is deterministic.
- `sum(shares) = total`.
- No share differs from its ideal by more than 1 paisa.

Reference signature:

```python
def split(total: int, split_type: SplitType, spec: dict[int, int]) -> dict[int, int]:
    ...
```

## 8. Balance Computation

Net for user `u` in group `g`:

```
net(u) = paid(u) - owed(u) + settled_out(u) - settled_in(u)
```

Where:

- `paid(u)`: sum of `amount_minor` on expenses where `payer_id = u`, with sign `+1` for `expense` and `-1` for `reversal`.
- `owed(u)`: sum of `share_minor` on splits for `u`, same sign rule via the parent expense.
- `settled_out(u)`: sum of settlements where `from_user = u`.
- `settled_in(u)`: sum of settlements where `to_user = u`.

Positive net means the group owes the user. Negative net means the user owes the group.

Implementation: one SQL query with `UNION ALL` and `GROUP BY user_id`. No Python loops over rows.

## 9. Debt Simplification

Input: map of user to net balance, non-zero entries only.

### Greedy solver

- Two heaps: debtors and creditors.
- Pop largest of each. Transfer `min(debt, credit)`. Push back the remainder.
- Complexity: O(n log n).
- Guarantee: at most `n - 1` transfers.

### Exact solver (n ≤ 16)

- [Certain] Minimizing transfers is NP-hard. It reduces to maximizing the number of zero-sum subsets.
- Let `m` be the count of non-zero users.
- `sum[mask]`: sum of balances in the subset.
- `dp[mask] = max over i in mask of dp[mask without i]`, plus 1 if `sum[mask] = 0`.
- Minimum transfers = `m - dp[full]`.
- Recover the subsets by storing the choice per mask.
- Settle each subset with the greedy solver. A subset of size `k` takes at most `k - 1` transfers.
- Complexity: O(2^m · m). Feasible up to about 16.

### Selection

- `m ≤ 16`: exact solver.
- `m > 16`: greedy solver.
- Response includes `"method": "exact"` or `"greedy"`.

### Required test

- One fixed case where greedy returns more transfers than exact. Documented in the README.

## 10. API Specification

Base path: `/api/v1`. All routes except register and login require `Authorization: Bearer <jwt>`.

### Auth

| Method | Path | Description |
|---|---|---|
| POST | `/auth/register` | Create user |
| POST | `/auth/login` | Return access token |

### Groups

| Method | Path | Description |
|---|---|---|
| POST | `/groups` | Create group. Caller becomes admin. |
| GET | `/groups` | List caller's groups |
| GET | `/groups/{id}` | Group detail and members |
| POST | `/groups/{id}/members` | Admin adds a member |
| DELETE | `/groups/{id}/members/{user_id}` | Remove member. Fails if balance is non-zero. |

### Expenses

| Method | Path | Description |
|---|---|---|
| POST | `/groups/{id}/expenses` | Create. Requires `Idempotency-Key` header. |
| GET | `/groups/{id}/expenses` | Paginated list, cursor based |
| GET | `/expenses/{id}` | Detail with splits |
| PUT | `/expenses/{id}` | Edit as reversal plus new expense, atomic |
| DELETE | `/expenses/{id}` | Create reversal |

### Balances and settlement

| Method | Path | Description |
|---|---|---|
| GET | `/groups/{id}/balances` | Net balance per member |
| GET | `/groups/{id}/simplify` | Transfer plan and method used |
| POST | `/groups/{id}/settlements` | Record a payment. Requires `Idempotency-Key`. |
| GET | `/groups/{id}/settlements` | Paginated list |

### Ops

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/ready` | DB connectivity |

### Example: create expense

Request:

```json
{
  "payer_id": 12,
  "amount_minor": 10000,
  "description": "Dinner",
  "split_type": "equal",
  "participants": [12, 14, 15]
}
```

Response `201`:

```json
{
  "id": 301,
  "group_id": 7,
  "payer_id": 12,
  "amount_minor": 10000,
  "kind": "expense",
  "splits": [
    {"user_id": 12, "share_minor": 3334},
    {"user_id": 14, "share_minor": 3333},
    {"user_id": 15, "share_minor": 3333}
  ]
}
```

### Error format

```json
{
  "code": "SPLIT_SUM_MISMATCH",
  "message": "Exact amounts must sum to the total.",
  "details": {}
}
```

| HTTP | Code examples |
|---|---|
| 400 | `INVALID_SPLIT`, `SPLIT_SUM_MISMATCH` |
| 401 | `UNAUTHENTICATED` |
| 403 | `NOT_A_MEMBER`, `NOT_ADMIN` |
| 404 | `NOT_FOUND` |
| 409 | `ALREADY_REVERSED`, `NON_ZERO_BALANCE` |
| 422 | `IDEMPOTENCY_KEY_REUSED` (same key, different payload) |

## 11. Idempotency Design

- Header: `Idempotency-Key`, required on expense and settlement creation.
- Server computes `request_hash` from the normalized body.
- Insert with `ON CONFLICT (group_id, idempotency_key) DO NOTHING`.
- If the insert returned no row, select the existing row.
  - Hash matches: return the original response with `200`.
  - Hash differs: return `422 IDEMPOTENCY_KEY_REUSED`.
- [Certain] The unique constraint, not application logic, provides the guarantee under parallel requests.

## 12. Concurrency and Transactions

- Each write endpoint runs in one transaction.
- Default isolation: `READ COMMITTED`.
- [Likely] This is enough, because balances are derived and rows are append-only.
- Edit flow: insert reversal, insert replacement, commit together.
- Reversal flow: `INSERT` guarded by `UNIQUE (reverses_id)`. A second attempt gets `409 ALREADY_REVERSED`.
- Membership removal: lock the member row with `SELECT ... FOR UPDATE`, compute balance, then delete in the same transaction.
- [Guessing] If a cached balance snapshot is added later, lock the group row during snapshot refresh.

## 13. Security Requirements

- Passwords hashed with argon2.
- JWT secret from environment. Never committed.
- Access token lifetime: 30 minutes.
- Every group route checks membership through one shared dependency.
- Users cannot read another group's expenses by guessing IDs.
- No request body logging on auth routes.
- Parameterized queries only.
- `.env` in `.gitignore`. `.env.example` committed.

## 14. Non-Functional Requirements

| Area | Target |
|---|---|
| Balance query p95 | under 50 ms at 10k expenses, local Docker |
| Expense create p95 | under 80 ms under 50 concurrent users |
| Correctness | Zero invariant violations in all property tests |
| Test coverage | 85 percent or higher on `services/` and `split_engine/` |
| Startup | `docker compose up` works from a clean clone |

Targets are initial. Replace with measured numbers after Day 11.

## 15. Testing Strategy

### Unit

- Split engine: all four types, edge cases.
- Simplification solvers.

### Property-based (Hypothesis)

| Property | Invariant |
|---|---|
| Random totals and weights: shares sum to total | I2 |
| Random expense sequences: nets sum to zero | I3 |
| Random balances: simplified transfers zero everything | I9 |
| Random balances: transfers at most n - 1 | I10 |
| Exact solver never worse than greedy | Solver quality |

### Integration

- Auth and membership enforcement, including IDOR attempts.
- Expense create, edit, delete round trip restores balances.
- Double reversal rejected.
- Member removal blocked with non-zero balance.

### Concurrency

- 50 parallel expense posts. Assert zero-sum after.
- 20 parallel posts with one idempotency key. Assert one row.
- Mixed settlements and expenses in parallel. Assert zero-sum after.
- Each thread uses its own DB session.

### Performance

- Seed 10k expenses with a script.
- Record `EXPLAIN ANALYZE` before and after indexing.
- Locust scenario: 80 percent reads, 20 percent writes.

## 16. Repository Layout

```
expense-splitter/
  app/
    main.py
    config.py
    db.py
    models/
    schemas/
    routers/
    services/
    repositories/
    split_engine/
    simplify/
    errors.py
  alembic/
  tests/
    unit/
    property/
    integration/
    concurrency/
  perf/
    seed.py
    locustfile.py
  docs/
    architecture.png
    erd.png
  docker-compose.yml
  Dockerfile
  pyproject.toml
  .env.example
  README.md
  PRD.md
```

## 17. Delivery Plan

| Day | Deliverable | Exit criteria |
|---|---|---|
| 1 | Repo, Compose, health route, ERD | `/health` served from Compose |
| 2 | Schema and Alembic migrations | Upgrade and downgrade both pass |
| 3 | Auth, users, groups, membership dependency | IDOR test passes |
| 4 | Split engine and property tests | I2 holds on random input |
| 5 | Expense creation with idempotency | Duplicate key returns original |
| 6 | Reversals and edits | Edit round trip restores balances |
| 7 | Balances and settlements | I3 holds in property test |
| 8 | Greedy simplification | I9 and I10 hold |
| 9 | Exact bitmask DP solver | Beats greedy on documented case |
| 10 | Concurrency test suite | All three scenarios green |
| 11 | Performance work | Before and after numbers recorded |
| 12 | CI, error format, pagination, README, diagrams | CI green, README complete |
| 13-15 | Buffer, then stretch | Only after Day 12 exit criteria |

Cut order if behind: stretch features first, then pagination polish. Never cut tests.

## 18. Acceptance Criteria

The project is done when all of these are true:

- [ ] `docker compose up` runs the API and Postgres from a clean clone.
- [ ] All invariants I1 to I10 have at least one test.
- [ ] Concurrency suite passes five times in a row.
- [ ] CI runs lint, type check, tests, and a migration up/down check.
- [ ] README contains the benchmark table with measured numbers.
- [ ] README explains why greedy is not optimal, with the counterexample.
- [ ] No secrets in git history.

## 19. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Bitmask DP takes longer than a day | Schedule slip | Ship greedy first on Day 8. Use buffer days. |
| Flaky concurrency tests | CI noise | Assert on final state, not timing. Fixed seeds. |
| Rounding bug in percentage splits | Wrong money | Basis points only. Property tests on every type. |
| Scope creep into frontend or Redis | Missed deadline | Non-goals list in section 2 is binding. |
| Reversal sign logic errors | Wrong balances | Round trip tests for edit and delete. |

## 20. Stretch Features

Order of priority:

1. CSV export of expenses and balances.
2. Activity feed.
3. Multi-currency with FX rate stored per expense.
4. Recurring expenses via a scheduler.

## 21. Resume Output

Target bullets, to be filled with measured numbers:

- Built a Splitwise-style FastAPI backend with integer-exact splitting and property-based tests covering ledger invariants.
- Implemented exact debt simplification via bitmask DP (n ≤ 16) with greedy fallback, reducing transfers by X percent over greedy on test groups.
- Guaranteed idempotent writes with DB constraints, verified under 50-way concurrent load.
- Balance queries p95 under X ms at 10k expenses after index tuning.

## 22. Open Questions

- Should group admins be able to edit other members' expenses? Default: no, only the creator or an admin.
- Should settlements be reversible? Default: no in v1.
- Soft cap on group size? Default: 50 members.
