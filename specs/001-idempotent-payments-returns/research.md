# Research: Safe retries for customer payments and sales returns

## R1. Where to store the key

- **Decision**: Store it on the row the request creates, in `customer_ledger` for payment lines and in
  `sales_returns`, as nullable `idempotency_key VARCHAR(80)` and `request_hash VARCHAR(64)`.
- **Rationale**: This is the pattern `sales_invoices` uses. The key lives as long as the record,
  since the spec says keys never expire. No extra table or cleanup job.
- **Alternatives**: a generic `idempotency_keys` table. It needs an extra write, a join and retention
  rules. Rejected as unneeded for two endpoints.

## R2. Uniqueness and concurrency

- **Decision**: Partial unique indexes `(tenant_id, idempotency_key) WHERE idempotency_key IS
  NOT NULL` on both tables. Payments: insert, and on `IntegrityError` roll back and replay the
  winner. Returns: look the key up *after* taking the existing `FOR UPDATE` lock on the invoice,
  so a concurrent duplicate sees the committed winner. Also catch `IntegrityError` for
  a duplicate aimed at a different invoice.
- **Rationale**: the unique constraint is the atomic claim that constitution IV requires. Check-then-insert
  alone is a race.

## R3. Request fingerprint

- **Decision**: SHA-256 of canonical JSON of `{target id, body without the key}` with sort_keys,
  in the shared helper `app/core/idempotency.request_hash`. The hash includes the target id, a customer or invoice,
  so a key reused on another customer or invoice is a different request (US1-AS4, US2-AS4).
- **Rationale**: matches the sales `_request_hash`. Amounts are serialized by Pydantic in JSON
  mode, so `100` and `100.00` compare equal after validation.

## R4. Replay answers

- **Decision**: A payment replay returns 200 with `CustomerOut` of the payment's customer, showing the current
  balance. A return replay returns 200 with the stored `ReturnOut` fields number, total, credit_reduction and
  cash_refund, read from the `sales_returns` row.
- **Rationale**: the response shapes stay the same. Only the status changes from 201 to 200, as for sales.

## R5. Browser key lifecycle

- **Decision**: the dialog keeps `{fingerprint, key}` of the last attempt. A submit with the same
  fingerprint reuses the key, and a changed request gets a new key. The dialog drops the key after success:
  the payment dialog unmounts on close and the return dialog resets. The key format is `pay-<uuid>` or `ret-<uuid>`,
  40 characters, within the 16 to 80 limit, built from `crypto.randomUUID()` like `newSaleKey()`.
