# Tasks: Safe retries for customer payments and sales returns

**Input**: Design documents from `/specs/001-idempotent-payments-returns/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md. The contract is in handoff/v1_001-idempotent-payments-returns_run-01.md.

**Tests**: Constitution principle VI requires one pytest per acceptance scenario and edge case,
named with its scenario ID. US3 is web-only, has no test runner and is verified in a browser.

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [x] T001 Confirm the local database is at 0010 and the API test suite is green before changes (`uv run pytest -q` in apps/api)

## Phase 2: Foundational (blocks US1 and US2)

- [x] T002 Create migration `apps/api/alembic/versions/0011_idempotent_payments_returns.py`: nullable `idempotency_key` VARCHAR(80) and `request_hash` VARCHAR(64) on `customer_ledger` and `sales_returns`, the both-or-neither CHECKs, and the partial unique indexes from data-model.md
- [x] T003 [P] Add the two columns to `CustomerLedgerEntry` in `apps/api/app/modules/customers/models.py` and `SalesReturn` in `apps/api/app/modules/sales/models.py`
- [x] T004 [P] Create `apps/api/app/core/idempotency.py` with `request_hash(target_id, payload) -> str` (SHA-256 of canonical JSON, key excluded) and the shared `KEY_REUSED` message constant; make `sales/service.py` reuse the message constant
- [x] T005 Apply 0011 locally with `uv run python migrate.py`

## Phase 3: User Story 1 - Payments once (P1) MVP

**Goal**: a repeated payment request is saved once. **Independent test**: US1 smoke (spec).

### Tests for User Story 1

- [x] T006 [P] [US1] Write tests `test_us1_as1` to `test_us1_as8` and the US1 edge cases (letter case, note, first attempt refused, keyless) in `apps/api/tests/test_idempotent_payments_returns.py`; run them red

### Implementation for User Story 1

- [x] T007 [US1] Add optional `idempotency_key`, 16 to 80 characters, to `PaymentIn` in `apps/api/app/modules/customers/schemas.py`
- [x] T008 [US1] Allow `post_entry` in `apps/api/app/modules/customers/ledger.py` to write the key and hash
- [x] T009 [US1] In `record_payment` (`customers/service.py`): look up the key, replay or refuse (422), else write with the key; on `IntegrityError` roll back and replay; return `(CustomerOut, created)`
- [x] T010 [US1] Router `customers/router.py`: 200 on replay, 201 on create
- [x] T011 [US1] Run US1 tests green

## Phase 4: User Story 2 - Returns once (P1)

**Goal**: a repeated return request is processed once. **Independent test**: US2 smoke (spec).

### Tests for User Story 2

- [x] T012 [P] [US2] Write tests `test_us2_as1` to `test_us2_as8` and the US2 edge cases (replay after later returns, first attempt refused) in the same test file; run them red

### Implementation for User Story 2

- [x] T013 [US2] Add optional `idempotency_key` to `ReturnIn` in `apps/api/app/modules/sales/schemas.py`
- [x] T014 [US2] In `create_return` (`sales/returns.py`): after locking the invoice, look up the key and replay (200) or refuse (422); store key and hash on the new return; on `IntegrityError` roll back and replay; return `(ReturnOut, created)`
- [x] T015 [US2] Router `sales/router.py`: 200 on replay, 201 on create
- [x] T016 [US2] Run US2 tests green

## Phase 5: User Story 3 - Screens send a key (P2)

**Goal**: the dialogs protect users without them noticing.

- [x] T017 [P] [US3] `apps/web/src/lib/sales.ts`: `newRequestKey(prefix)` and a `useRetryKey()`-style helper that reuses a key while the request fingerprint is unchanged; add `idempotency_key` to `createReturn` and `recordPayment` bodies (`lib/customers.ts`)
- [x] T018 [US3] Payment dialog in `apps/web/src/app/(app)/customers/[id]/page.tsx` sends the key (US3-AS1 to AS3, AS5)
- [x] T019 [US3] Return dialog in `apps/web/src/components/sales/return-dialog.tsx` sends the key and resets it after success (US3-AS4, AS5)
- [x] T020 [US3] Browser check on a production build: double submit of a payment and a return leaves one record

## Phase 6: Polish & Cross-Cutting

- [x] T021 Full API checks: `uv run pytest -q`, `ruff check .`, `ruff format --check .`, `mypy app`
- [x] T022 [P] Web checks: `pnpm --filter web typecheck`, `lint`, `build`
- [x] T023 Export the after-contract, diff it with the before-contract, write the handoff
- [x] T024 Update `test-cases.md` if anything changed during implementation

## Dependencies & Execution Order

- Phase 2 blocks US1 and US2. US1 and US2 are independent of each other. US3 needs US1 and US2's API.
- Within a story, the order is red tests, then schema, service, router, then green tests.

## Parallel Opportunities

- T003 and T004 can run in parallel. The T006 and T012 tests can be written in parallel. T017 can run in parallel with T013 to T015.

## Implementation Strategy

MVP is US1, payments. US2 follows the same pattern. US3 makes the screens send keys.
