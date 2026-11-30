# Data model: Safe retries for customer payments and sales returns

Migration `0011_idempotent_payments_returns` is additive. No existing row changes.

## customer_ledger (append-only; RLS by tenant)

| Column | Type | Null | Notes |
|---|---|---|---|
| idempotency_key | VARCHAR(80) | yes | set only on payment lines created with a key |
| request_hash | VARCHAR(64) | yes | SHA-256 hex of `{customer_id, amount, note}` |

- `ck_customer_ledger_idempotency`: `CHECK ((idempotency_key IS NULL) = (request_hash IS NULL))`
- `UNIQUE INDEX uq_customer_ledger_idempotency ON (tenant_id, idempotency_key) WHERE idempotency_key IS NOT NULL`
- Written only in the INSERT, so the append-only trigger and revoked UPDATE are unaffected.

## sales_returns (RLS by tenant)

| Column | Type | Null | Notes |
|---|---|---|---|
| idempotency_key | VARCHAR(80) | yes | set when the return was requested with a key |
| request_hash | VARCHAR(64) | yes | SHA-256 hex of `{invoice_id, lines, reason}` |

- `ck_sales_returns_idempotency`: `CHECK ((idempotency_key IS NULL) = (request_hash IS NULL))`
- `UNIQUE INDEX uq_sales_returns_idempotency ON (tenant_id, idempotency_key) WHERE idempotency_key IS NOT NULL`

## Grants

This change adds no table, so `infrastructure/db/grants.sql` needs no change. `migrate.py` re-applies it anyway.
