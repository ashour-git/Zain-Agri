# Tasks: Today's sales on the dashboard

- [x] T001 [US1][US2] Write `apps/api/tests/test_sales_today.py`: one test per scenario (US1-AS1 to AS4, AS6; US2-AS1, AS2) and edge cases (DST day, negative net, return on yesterday's invoice); run red
  - Verify: `uv run pytest tests/test_sales_today.py -q` fails for the missing route
- [x] T002 Add `cairo_day(now)` in `app/core/clock.py`
- [x] T003 [US1][US2] `TodaySalesOut` schema, `today_summary` service, `GET /api/v1/sales/today` route with `_now()`
  - Verify: T001 tests pass; ruff and mypy are clean
- [x] T004 [US1][US2] Web: `getTodaySales()`; dashboard card with net, count, credit, returns, link; hidden without `sales.operate`
  - Verify: `pnpm --filter web typecheck`, `lint`, `build`
- [x] T005 Browser check at 420 px and 1200 px (US1-AS2, AS5; US2-AS1)
- [x] T006 Full checks: `uv run pytest -q`, ruff, format, mypy; web typecheck, lint, build
