# Implementation Plan: Safe retries for customer payments and sales returns

**Branch**: `feat/idempotent-payments-returns` | **Date**: 2026-11-16 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/001-idempotent-payments-returns/spec.md`

## Summary

Add an optional `idempotency_key` to `POST /api/v1/customers/{customer_id}/payments` and
`POST /api/v1/sales/{invoice_id}/returns`, handled the same way as the existing sales key. The API stores
it with a SHA-256 fingerprint on the row it creates. A per-shop partial unique
index claims it. The same request gets a replay with 200, and a different request gets 422. The
payment and return dialogs in the web app send a key per submission intent.

## Technical Context

**Language/Version**: Python 3.13 for the API, TypeScript 5 and React 19 for the web
**Primary Dependencies**: FastAPI, SQLAlchemy 2 async, psycopg 3, Alembic; Next.js 16
**Storage**: PostgreSQL with RLS, on Neon in production; tables `customer_ledger`, `sales_returns`
**Testing**: pytest against the local PostgreSQL as `zain_app`, using the existing `tests/` fixtures.
The web has no test runner, so US3 is verified in a browser on a production build
**Target Platform**: serverless API on Vercel fra1, and the Next.js web
**Project Type**: web application in apps/api and apps/web
**Performance Goals**: a replay costs one indexed lookup; no measurable change to a first write
**Constraints**: additive, backward-compatible API change. The append-only ledger gets no UPDATE.
**Scale/Scope**: 2 endpoints, 2 tables, 2 dialogs

## Constitution Check

| Principle | Check | Result |
|---|---|---|
| I. Tenant isolation | Keys unique per `(tenant_id, idempotency_key)`; lookups filter by tenant and run under RLS | Pass |
| II. Append-only | Key and fingerprint are written in the INSERT; no UPDATE of ledger rows; new columns nullable so existing rows are untouched | Pass |
| III. One transaction, audited | Key claimed in the same transaction as the payment or return and its audit row; a refused attempt rolls back and remembers nothing | Pass |
| IV. Safe to retry | This feature implements the principle for payments and returns | Pass |
| V. Arabic-first | Reuses the existing Arabic message for a reused key; no new message | Pass |
| VI. Verified | pytest per scenario, ruff, format, mypy, web typecheck, lint and build, browser check | Pass |

Post-design re-check: unchanged, Pass.

## Project Structure

### Documentation (this feature)

```text
specs/001-idempotent-payments-returns/
├── plan.md              # This file
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── handoff/            # v1_001-idempotent-payments-returns_run-01.md (verified contract in Appendix B)
├── test-cases.md        # Manual test cases
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
apps/api/
├── alembic/versions/0011_idempotent_payments_returns.py   # new: columns + partial unique indexes
├── app/core/idempotency.py                                 # new: request fingerprint helper
├── app/modules/customers/{models,schemas,service,router}.py
├── app/modules/sales/{models,schemas,returns,router}.py
└── tests/test_idempotent_payments_returns.py               # new: one test per scenario ID
apps/web/src/
├── lib/{customers,sales}.ts                                # key in request bodies, key helper
├── app/(app)/customers/[id]/page.tsx                       # payment dialog sends a key
└── components/sales/return-dialog.tsx                      # return dialog sends a key
```

**Structure Decision**: keep the existing web-application layout in apps/api and apps/web. No new module.

## Complexity Tracking

None.
