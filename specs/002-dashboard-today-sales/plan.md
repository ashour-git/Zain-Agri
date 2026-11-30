# Implementation Plan: Today's sales on the dashboard

**Branch**: `feat/dashboard-today-sales` | **Date**: 2026-11-16 | **Spec**: [spec.md](./spec.md)

## Summary

A read-only `GET /api/v1/sales/today` returns the shop's figures for the Cairo calendar day.
A caller who cannot see all invoices gets only their own figures. The dashboard card calls it in
parallel with its existing requests and shows net sales, invoice count, credit and returns.

## Technical Context

**Language/Version**: Python 3.13, TypeScript 5. **Dependencies**: FastAPI, SQLAlchemy 2, Next.js 16
**Storage**: PostgreSQL. Reads `sales_invoices` and `sales_returns`. Invoices have an index on `(tenant_id, created_at)`. A shop records few returns per day.
**Testing**: pytest, with tests monkeypatching `sales.router._now` to set `now`. Browser check for the card.
**Constraints**: no writes. The server computes "today" in `Africa/Cairo` with `zoneinfo`

## Design

- `app/core/clock.py`: `cairo_day(now: datetime) -> tuple[datetime, datetime]` returns the UTC start, inclusive, and end, exclusive, of the Cairo date containing `now`.
- `sales/schemas.py`: `TodaySalesOut(date, scope, invoices, sales_total, paid, credit, returns_total, net)`.
- `sales/service.py`: `today_summary(db, context, actor_id, now)` runs one aggregate over invoices and one over returns. Both filter by tenant and the day range. When `sees_all_sales` is false, both also filter on `created_by == actor_id`.
- `sales/router.py`: declares `GET /today` before `/{invoice_id}`, and has a module function `_now()`.
- Web: `getTodaySales()` in `lib/sales.ts`; the «مبيعات اليوم» card in `app/(app)/page.tsx`. Its title is «مبيعاتك اليوم» for scope `mine`. It shows only with `sales.operate` and links to `/sales/history`.

## Constitution Check

| Principle | Check | Result |
|---|---|---|
| I. Tenant isolation | RLS and tenant filter | Pass |
| II. Append-only | Read-only | Pass |
| III. Transactions | Nothing written | Pass |
| IV. Safe to retry | GET | Pass |
| V. Arabic-first | Arabic copy, Western digits | Pass |
| VI. Verified | Tests per scenario and full checks | Pass |

## Risks

- Day-boundary and DST mistakes. Tests cover 23:50 and 00:10 Cairo time and the 2026 DST change day.
- `/{invoice_id}` shadowing `/today`. The router declares `/today` first, and a test calls it.
