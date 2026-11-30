"""Today's sales summary for the dashboard (specs/002-dashboard-today-sales).

"Today" is the Cairo calendar day. Rows are moved in time with SQL and the
server's clock is frozen through ``app.modules.sales.router._now``.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import cairo_day
from app.modules.identity.models import MembershipRole
from app.modules.sales import router as sales_router
from tests.sales_support import SALES, line, sale_body, sell, stocked_product
from tests.support import auth_header, login, make_membership, make_user, seeded_login

CAIRO = ZoneInfo("Africa/Cairo")
TODAY = f"{SALES}/today"
# A fixed "now": 2026-11-16 14:00 in Cairo.
NOW = datetime(2026, 11, 16, 14, 0, tzinfo=CAIRO).astimezone(UTC)


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sales_router, "_now", lambda: NOW)


async def _at(session: AsyncSession, table: str, row_id: str, when: datetime) -> None:
    assert table in {"sales_invoices", "sales_returns"}  # fixed names, never user input
    sql = f"UPDATE {table} SET created_at = :w WHERE id = :i"  # noqa: S608 - fixed table names
    await session.execute(text(sql), {"w": when, "i": row_id})
    await session.commit()


def _cairo(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=CAIRO)


async def _today(client: AsyncClient, headers: dict[str, str]) -> dict[str, Any]:
    response = await client.get(TODAY, headers=headers)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def _customer(client: AsyncClient, headers: dict[str, str]) -> str:
    response = await client.post("/api/v1/customers", json={"name": "الحاج سيد"}, headers=headers)
    customer_id: str = response.json()["id"]
    return customer_id


def test_cairo_day_is_the_local_calendar_day_even_on_the_dst_change() -> None:
    """Edge case: DST · FR-002"""
    for moment in (
        NOW,
        datetime(2026, 10, 29, 12, tzinfo=UTC),
        datetime(2026, 4, 24, 12, tzinfo=UTC),
    ):
        start, end = cairo_day(moment)
        tick = timedelta(microseconds=1)
        day = moment.astimezone(CAIRO).date()
        # The first instant of the Cairo date (01:00 on a spring-forward day,
        # when local midnight does not exist) and the first instant of the next.
        assert start.astimezone(CAIRO).date() == day
        assert (start - tick).astimezone(CAIRO).date() == day - timedelta(days=1)
        assert end.astimezone(CAIRO).date() == day + timedelta(days=1)
        assert (end - tick).astimezone(CAIRO).date() == day
        assert start <= moment < end
        assert timedelta(hours=23) <= end - start <= timedelta(hours=25)


async def test_us1_as1_no_sales_today(client: AsyncClient, owner_session: AsyncSession) -> None:
    """US1-AS1"""
    _, headers, _, _ = await seeded_login(client, owner_session)

    body = await _today(client, headers)

    assert body == {
        "date": "2026-11-16",
        "scope": "shop",
        "invoices": 0,
        "sales_total": "0.00",
        "paid": "0.00",
        "credit": "0.00",
        "returns_total": "0.00",
        "net": "0.00",
    }


async def test_us1_as2_totals_count_and_credit(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US1-AS2 · Independent test"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    product = await stocked_product(client, headers, quantity="20", sale_price="50.00")
    customer_id = await _customer(client, headers)
    cash = await sell(client, headers, sale_body([line(product, "2")]))
    credit = await sell(
        client, headers, sale_body([line(product)], customer_id=customer_id, paid="20")
    )
    for invoice in (cash, credit):
        await _at(owner_session, "sales_invoices", invoice["id"], _cairo(16, 10))

    body = await _today(client, headers)

    assert (body["invoices"], body["sales_total"], body["paid"], body["credit"]) == (
        2,
        "150.00",
        "120.00",
        "30.00",
    )
    assert body["net"] == "150.00"


async def test_us1_as3_cairo_midnight_boundary(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US1-AS3 · SC-001"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    product = await stocked_product(client, headers, quantity="20", sale_price="10.00")
    late = await sell(client, headers, sale_body([line(product)]))
    early = await sell(client, headers, sale_body([line(product, "3")]))
    await _at(owner_session, "sales_invoices", late["id"], _cairo(15, 23, 50))
    await _at(owner_session, "sales_invoices", early["id"], _cairo(16, 0, 10))

    body = await _today(client, headers)

    assert (body["invoices"], body["sales_total"]) == (1, "30.00")


async def test_us1_as4_todays_returns_lower_net_even_for_older_invoices(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US1-AS4 · Edge cases: return on yesterday's invoice, negative net"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    product = await stocked_product(client, headers, quantity="20", sale_price="10.00")
    yesterday = await sell(client, headers, sale_body([line(product, "4")]))
    await _at(owner_session, "sales_invoices", yesterday["id"], _cairo(15, 12))
    response = await client.post(
        f"{SALES}/{yesterday['id']}/returns",
        json={
            "lines": [{"line_id": yesterday["lines"][0]["id"], "quantity": "4"}],
            "reason": "مرتجع",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    await _at(owner_session, "sales_returns", response.json()["id"], _cairo(16, 9))

    body = await _today(client, headers)

    assert (body["invoices"], body["sales_total"]) == (0, "0.00")
    assert (body["returns_total"], body["net"]) == ("40.00", "-40.00")


async def test_us1_as6_another_shop_is_never_counted(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US1-AS6 · FR-004"""
    _, mine, _, _ = await seeded_login(client, owner_session, tenant_name="متجري")
    _, theirs, _, _ = await seeded_login(client, owner_session, tenant_name="متجر آخر")
    product = await stocked_product(client, theirs, sale_price="99.00")
    invoice = await sell(client, theirs, sale_body([line(product)]))
    await _at(owner_session, "sales_invoices", invoice["id"], _cairo(16, 11))

    assert (await _today(client, mine))["invoices"] == 0
    assert (await _today(client, theirs))["sales_total"] == "99.00"


async def test_us2_as1_cashier_sees_only_their_own_sales(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US2-AS1 · FR-003"""
    _, owner, tenant, _ = await seeded_login(client, owner_session)
    product = await stocked_product(client, owner, quantity="20", sale_price="10.00")
    cashier_user = await make_user(owner_session)
    await make_membership(
        owner_session, tenant=tenant, user=cashier_user, role=MembershipRole.CASHIER
    )
    await owner_session.commit()
    cashier = auth_header(await login(client, cashier_user.email, tenant_id=tenant.id))
    by_owner = await sell(client, owner, sale_body([line(product, "10")]))
    by_cashier = await sell(client, cashier, sale_body([line(product, "3")]))
    for invoice in (by_owner, by_cashier):
        await _at(owner_session, "sales_invoices", invoice["id"], _cairo(16, 12))

    mine = await _today(client, cashier)
    shop = await _today(client, owner)

    assert (mine["scope"], mine["invoices"], mine["sales_total"]) == ("mine", 1, "30.00")
    assert (shop["scope"], shop["invoices"], shop["sales_total"]) == ("shop", 2, "130.00")


async def test_us2_as2_without_selling_permission_is_refused(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US2-AS2 · FR-004"""
    _, _, tenant, _ = await seeded_login(client, owner_session)
    keeper = await make_user(owner_session)
    await make_membership(
        owner_session, tenant=tenant, user=keeper, role=MembershipRole.INVENTORY_MANAGER
    )
    await owner_session.commit()
    headers = auth_header(await login(client, keeper.email, tenant_id=tenant.id))

    assert (await client.get(TODAY, headers=headers)).status_code == 403
