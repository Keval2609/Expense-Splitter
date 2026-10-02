# Expense Splitter ERD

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
