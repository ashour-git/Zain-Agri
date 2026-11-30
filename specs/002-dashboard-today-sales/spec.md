# Feature Specification: Today's sales on the dashboard

**Feature Branch**: `feat/dashboard-today-sales`
**Created**: 2026-11-16
**Status**: Approved 2026-11-16 by the owner, who chose "A"
**Input**: User description: "Today's sales on dashboard" (the «مبيعات اليوم» card on «نظرة عامة»
still shows "—" and «تظهر بعد تفعيل نقطة البيع» although sales are live)

## Objective

The shop owner opens the app in the morning, at noon, or before closing and wants one answer:
how much did we sell today? The dashboard card reserved for this answer will show real figures.
Success means the number on the card always equals what the shop's invoices say for today, on the
shop's own clock in Egypt, and tapping it opens today's invoices.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See today's sales at a glance (Priority: P1)

The owner or manager opens «نظرة عامة» and sees today's net sales for the whole shop, how many
invoices made it, and how much of it went on credit («آجل»).

**Why this priority**: a shop owner checks this number more than any other. The card is already on
screen and shows nothing.

**Independent Test**: make two sales today, one cash sale of 100 and one credit sale of 50 with 20 paid. Open the
dashboard. The card shows 150.00 ج.م from 2 invoices, of which 30.00 on credit.

**Acceptance Scenarios**:

1. **Given** no sales today, **When** the owner opens the dashboard, **Then** the card shows
   0.00 ج.م and «لا فواتير اليوم بعد».
2. **Given** sales of 100 (cash) and 50 (credit, paid 20) today, **When** the owner opens the
   dashboard, **Then** the card shows 150.00 ج.م, «من 2 فاتورة», and «آجل 30.00».
3. **Given** a sale yesterday at 23:50 Cairo time and one today at 00:10, **When** the dashboard
   is opened today, **Then** only today's sale counts.
4. **Given** a return of 40 recorded today (on any invoice, even yesterday's), **When** the
   dashboard is opened, **Then** the card shows sales minus today's returns and «مرتجعات 40.00».
5. **Given** the owner taps the card, **When** it opens, **Then** they land on the invoice list.
6. **Given** another shop sold today, **When** this owner opens the dashboard, **Then** the other
   shop's sales are never included.

---

### User Story 2 - A cashier sees their own sales today (Priority: P2)

A cashier sees «مبيعاتك اليوم», which counts only the invoices they made. The invoice list uses the same rule.

**Why this priority**: cashiers count their drawer at the end of a shift. The whole
shop's total would contradict the invoice list they can see.

**Independent Test**: the owner sells 100 and the cashier sells 30 today. The cashier's card shows 30.00 and
the owner's shows 130.00.

**Acceptance Scenarios**:

1. **Given** the owner sold 100 and the cashier 30 today, **When** the cashier opens the
   dashboard, **Then** the card is titled «مبيعاتك اليوم» and shows 30.00 from 1 invoice.
2. **Given** a user without the selling permission, **When** they open the dashboard, **Then**
   the card is not shown.

### Edge Cases

- US1: On Egypt's daylight-saving switch day, "today" is the Cairo calendar date, whatever the offset.
- US1: A return today on yesterday's invoice lowers today's net, because the money left the drawer today.
- US1: Net can be negative on a day with more returns than sales. The card shows it as a negative amount.
- US1: The card refreshes with the dashboard's existing «تحديث» button.
- US1: Loading shows the existing skeleton. An error shows "—" and the other cards still work.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A new read endpoint returns today's figures for the signed-in shop: invoice count,
  sales total, paid now, credit, returns total, net, and the date. Net is sales total minus returns total.
- **FR-002**: "Today" is the calendar date in `Africa/Cairo`. The server computes the day's start
  and end. The browser never does.
- **FR-003**: The owner and manager see all invoices and get the whole shop. Other users with
  `sales.operate` get only invoices and returns they created.
- **FR-004**: The endpoint requires `sales.operate`. RLS isolates tenants, as for every other read.
- **FR-005**: The dashboard card shows net as money in Western digits with ج.م, the invoice count,
  credit when above 0, returns when above 0, and links to `/sales/history`.
- **FR-006**: The endpoint is read-only. It writes nothing and adds no audit entry.

### Key Entities

- **Today's summary** is computed and not stored. Fields: date, invoices, sales_total, paid, credit,
  returns_total, net, scope (`shop` or `mine`).

## Success Criteria *(mandatory)*

- **SC-001**: For any test day, the card equals the sum of that day's invoices and returns.
  Tests check this at the boundary times 23:59 and 00:00 Cairo.
- **SC-002**: The summary answers in under 300 ms on production for a shop with 1,000 invoices
  that day. It runs one query on the existing `(tenant_id, created_at)` index.
- **SC-003**: Opening the dashboard costs one extra request, in parallel with the existing ones.

## Assumptions

- Net subtracts returns made today, not returns of today's invoices. This matches the cash drawer.
- The card does **not** include payments collected from credit customers today, because they are not sales.
  They can get a separate card later.
- This change covers one day only. It adds no date picker and no week or month view.
- The database stores times in UTC (`created_at TIMESTAMPTZ`), so the Cairo day is a UTC range.

## Engineering Context

**Tech stack**: FastAPI and SQLAlchemy 2 async on Python 3.13, PostgreSQL with RLS, Next.js 16,
React 19, Tailwind 4. The standard library `zoneinfo` handles `Africa/Cairo`.

**Commands**:

```powershell
cd apps/api
uv run pytest tests/test_sales_today.py -q   # new tests
uv run pytest -q; uv run ruff check .; uv run ruff format --check .; uv run mypy app
cd ../..
pnpm --filter web typecheck; pnpm --filter web lint; pnpm --filter web build
```

**Project structure** (files this change touches):

```text
apps/api/app/modules/sales/service.py     # today_summary(db, context, actor_id, now)
apps/api/app/modules/sales/schemas.py     # TodaySalesOut
apps/api/app/modules/sales/router.py      # GET /api/v1/sales/today (before /{invoice_id})
apps/api/tests/test_sales_today.py        # one test per scenario ID
apps/web/src/lib/sales.ts                 # getTodaySales()
apps/web/src/app/(app)/page.tsx           # the card
```

**Code style** (match the existing service functions):

```python
async def today_summary(
    db: AsyncSession, context: TenantContext, actor_id: uuid.UUID, now: datetime
) -> TodaySalesOut:
    start, end = cairo_day(now)          # UTC bounds of the Cairo calendar day
    ...
```

Money goes through `money()`. The route sits under `/api/v1/sales`. Arabic copy uses plain words. Tests take
`now` as a parameter, so they test day boundaries without waiting for midnight.

**Testing strategy**: pytest against local PostgreSQL as `zain_app`, with the existing fixtures. One test
per acceptance scenario and edge case, including the 23:50 and 00:10 boundary and the DST day. The web has
no test runner, so verify the card in a browser on a production build at 420 px and 1200 px.

**Boundaries**:

- Always: run the full checks above; keep the endpoint read-only; reuse the cashier-visibility
  rule from the invoice list.
- Ask first: storing daily totals in a table, adding a date picker, counting customer payments.
- Never: compute "today" in the browser; include another shop's data; add a dependency for time zones.

## Open Questions

1. Should net subtract **today's returns** (drawer view, assumed) or only returns **of today's
   invoices**?
2. Should a cashier see only their own sales (assumed) or the shop's total?
3. Should credit payments collected today appear on this card (assumed no)?
