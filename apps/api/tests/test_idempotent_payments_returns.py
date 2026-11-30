"""Safe retries for customer payments and sales returns.

Spec: specs/001-idempotent-payments-returns/spec.md. Each test names the
scenario (US<n>-AS<m>) and the manual case (US<n>-TC-<nn>) it automates.
"""

import asyncio
from decimal import Decimal
from typing import Any

from httpx import AsyncClient, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.models import MembershipRole
from tests.sales_support import SALES, balance_of, line, sale_body, sell, stocked_product
from tests.support import auth_header, login, make_membership, make_user, seeded_login

CUSTOMERS = "/api/v1/customers"
K1 = "pay-key-0000000001"
K2 = "pay-key-0000000002"
REUSED = "هذا الطلب أُرسل من قبل ببيانات مختلفة."


async def _customer(
    client: AsyncClient, headers: dict[str, str], name: str = "الحاج سيد", owes: str = "300"
) -> str:
    body: dict[str, Any] = {"name": name}
    if owes != "0":
        body["opening_balance"] = owes
    response = await client.post(CUSTOMERS, json=body, headers=headers)
    assert response.status_code == 201, response.text
    customer_id: str = response.json()["id"]
    return customer_id


async def _pay(
    client: AsyncClient,
    headers: dict[str, str],
    customer_id: str,
    amount: str = "100",
    key: str | None = K1,
    note: str | None = None,
) -> Response:
    body: dict[str, Any] = {"amount": amount}
    if key is not None:
        body["idempotency_key"] = key
    if note is not None:
        body["note"] = note
    return await client.post(f"{CUSTOMERS}/{customer_id}/payments", json=body, headers=headers)


async def _statement(client: AsyncClient, headers: dict[str, str], customer_id: str) -> dict:
    response = await client.get(f"{CUSTOMERS}/{customer_id}/statement", headers=headers)
    assert response.status_code == 200, response.text
    result: dict = response.json()
    return result


def _payments(statement: dict) -> list[dict]:
    return [line for line in statement["lines"] if line["kind"] == "payment"]


async def _audit_count(session: AsyncSession, tenant_id: object, action: str) -> int:
    count: int = (
        await session.execute(
            text("SELECT count(*) FROM audit_logs WHERE tenant_id = :t AND action = :a"),
            {"t": tenant_id, "a": action},
        )
    ).scalar_one()
    return count


# --- US1: payments ---------------------------------------------------------------


async def test_us1_as1_new_keyed_payment_is_saved(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US1-AS1 · US1-TC-02"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    customer_id = await _customer(client, headers)

    response = await _pay(client, headers, customer_id)

    assert response.status_code == 201, response.text
    assert response.json()["balance"] == "200.00"
    assert len(_payments(await _statement(client, headers, customer_id))) == 1


async def test_us1_as2_same_request_is_replayed_without_writing(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US1-AS2 · US1-TC-01, US1-TC-03"""
    _, headers, tenant, _ = await seeded_login(client, owner_session)
    customer_id = await _customer(client, headers)
    await _pay(client, headers, customer_id)

    again = await _pay(client, headers, customer_id)

    assert again.status_code == 200, again.text
    assert again.json()["id"] == customer_id
    assert again.json()["balance"] == "200.00"
    assert len(_payments(await _statement(client, headers, customer_id))) == 1
    assert await _audit_count(owner_session, tenant.id, "customer.payment") == 1


async def test_us1_as3_same_key_different_amount_is_refused(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US1-AS3 · US1-TC-04"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    customer_id = await _customer(client, headers)
    await _pay(client, headers, customer_id, amount="100")

    other = await _pay(client, headers, customer_id, amount="150")

    assert other.status_code == 422
    assert other.json()["error"]["message"] == REUSED
    assert (await _statement(client, headers, customer_id))["balance"] == "200.00"


async def test_us1_as4_same_key_other_customer_is_refused(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US1-AS4 · US1-TC-05"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    customer_a = await _customer(client, headers, "الحاج سيد")
    customer_b = await _customer(client, headers, "مزرعة الأمل", owes="0")
    await _pay(client, headers, customer_a)

    other = await _pay(client, headers, customer_b)

    assert other.status_code == 422
    assert _payments(await _statement(client, headers, customer_b)) == []


async def test_us1_as5_keyless_payments_behave_as_before(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US1-AS5 · US1-TC-06 · SC-004"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    customer_id = await _customer(client, headers)

    first = await _pay(client, headers, customer_id, amount="50", key=None)
    second = await _pay(client, headers, customer_id, amount="50", key=None)

    assert (first.status_code, second.status_code) == (201, 201)
    statement = await _statement(client, headers, customer_id)
    assert len(_payments(statement)) == 2
    assert statement["balance"] == "200.00"


async def test_us1_as6_simultaneous_duplicates_make_one_payment(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US1-AS6 · US1-TC-07 · SC-002"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    customer_id = await _customer(client, headers)

    responses = await asyncio.gather(
        *(_pay(client, headers, customer_id, key=K2) for _ in range(3))
    )

    assert {r.status_code for r in responses} <= {200, 201}, [r.text for r in responses]
    assert sum(r.status_code == 201 for r in responses) == 1
    assert {r.json()["id"] for r in responses} == {customer_id}
    assert len(_payments(await _statement(client, headers, customer_id))) == 1


async def test_us1_as7_another_shop_can_use_the_same_key(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US1-AS7 · US1-TC-08 · FR-008"""
    _, mine, _, _ = await seeded_login(client, owner_session, tenant_name="متجري")
    _, theirs, _, _ = await seeded_login(client, owner_session, tenant_name="متجر آخر")
    my_customer = await _customer(client, mine)
    their_customer = await _customer(client, theirs, "عميل آخر")
    await _pay(client, mine, my_customer)

    response = await _pay(client, theirs, their_customer)

    assert response.status_code == 201, response.text
    assert response.json()["id"] == their_customer
    assert (await _statement(client, mine, my_customer))["balance"] == "200.00"


async def test_us1_as8_key_length_limits(client: AsyncClient, owner_session: AsyncSession) -> None:
    """US1-AS8 · US1-TC-09"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    customer_id = await _customer(client, headers, owes="1000")

    codes = [
        (await _pay(client, headers, customer_id, amount="1", key="k" * length)).status_code
        for length in (15, 16, 80, 81)
    ]

    assert codes == [422, 201, 201, 422]
    assert len(_payments(await _statement(client, headers, customer_id))) == 2


async def test_us1_edges_case_note_and_refused_first_attempt(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US1 edge cases · US1-TC-10 · FR-010"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    customer_id = await _customer(client, headers)

    upper = await _pay(client, headers, customer_id, amount="10", key=K1.upper())
    lower = await _pay(client, headers, customer_id, amount="10", key=K1)
    noted = await _pay(client, headers, customer_id, amount="10", key=K1, note="دفع كاش")
    missing = await _pay(
        client, headers, "00000000-0000-4000-8000-000000000000", amount="10", key=K2
    )
    valid = await _pay(client, headers, customer_id, amount="10", key=K2)

    assert (upper.status_code, lower.status_code) == (201, 201)
    assert noted.status_code == 422
    assert missing.status_code == 404
    assert valid.status_code == 201


# --- US2: returns ----------------------------------------------------------------

R1 = "ret-key-0000000001"
R2 = "ret-key-0000000002"


async def _return(
    client: AsyncClient,
    headers: dict[str, str],
    invoice: dict,
    quantity: str = "1",
    key: str | None = R1,
    reason: str = "الزبون رجّع الصنف",
) -> Response:
    body: dict[str, Any] = {
        "lines": [{"line_id": invoice["lines"][0]["id"], "quantity": quantity}],
        "reason": reason,
    }
    if key is not None:
        body["idempotency_key"] = key
    return await client.post(f"{SALES}/{invoice['id']}/returns", json=body, headers=headers)


async def _count(session: AsyncSession, sql: str, **params: object) -> int:
    value: int = (await session.execute(text(sql), params)).scalar_one()
    return value


async def test_us2_as1_new_keyed_return_is_saved(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US2-AS1 · US2-TC-02"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    product = await stocked_product(client, headers, quantity="10")
    invoice = await sell(client, headers, sale_body([line(product, "4")]))

    response = await _return(client, headers, invoice)

    assert response.status_code == 201, response.text
    assert response.json()["number"] == 1
    assert await balance_of(client, headers, product["id"]) == Decimal("7")


async def test_us2_as2_same_request_is_replayed_without_writing(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US2-AS2 · US2-TC-01, US2-TC-03"""
    _, headers, tenant, _ = await seeded_login(client, owner_session)
    product = await stocked_product(client, headers, quantity="10")
    customer_id = await _customer(client, headers, owes="0")
    invoice = await sell(
        client, headers, sale_body([line(product, "4")], customer_id=customer_id, paid="0")
    )
    first = (await _return(client, headers, invoice)).json()

    again = await _return(client, headers, invoice)

    assert again.status_code == 200, again.text
    assert again.json() == first
    assert await balance_of(client, headers, product["id"]) == Decimal("7")
    returns = await _count(
        owner_session, "SELECT count(*) FROM sales_returns WHERE tenant_id = :t", t=tenant.id
    )
    statement_returns = [
        row
        for row in (await _statement(client, headers, customer_id))["lines"]
        if row["kind"] == "return"
    ]
    assert returns == 1
    assert len(statement_returns) == 1
    assert await _audit_count(owner_session, tenant.id, "sale.returned") == 1


async def test_us2_as3_same_key_different_lines_is_refused(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US2-AS3 · US2-TC-04"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    product = await stocked_product(client, headers, quantity="10")
    invoice = await sell(client, headers, sale_body([line(product, "4")]))
    await _return(client, headers, invoice, quantity="1")

    other = await _return(client, headers, invoice, quantity="2")

    assert other.status_code == 422
    assert other.json()["error"]["message"] == REUSED
    assert await balance_of(client, headers, product["id"]) == Decimal("7")


async def test_us2_as4_same_key_other_invoice_is_refused(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US2-AS4 · US2-TC-05"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    product = await stocked_product(client, headers, quantity="10")
    first = await sell(client, headers, sale_body([line(product, "4")]))
    second = await sell(client, headers, sale_body([line(product, "4")]))
    await _return(client, headers, first)

    other = await _return(client, headers, second)

    assert other.status_code == 422
    assert await balance_of(client, headers, product["id"]) == Decimal("3")


async def test_us2_as5_keyless_returns_behave_as_before(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US2-AS5 · US2-TC-06 · SC-004"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    product = await stocked_product(client, headers, quantity="10")
    invoice = await sell(client, headers, sale_body([line(product, "4")]))

    first = await _return(client, headers, invoice, quantity="3", key=None)
    second = await _return(client, headers, invoice, quantity="3", key=None)

    assert first.status_code == 201
    assert second.status_code == 422  # only 1 piece is left to return


async def test_us2_as6_simultaneous_duplicates_make_one_return(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US2-AS6 · US2-TC-07 · SC-002"""
    _, headers, tenant, _ = await seeded_login(client, owner_session)
    product = await stocked_product(client, headers, quantity="10")
    invoice = await sell(client, headers, sale_body([line(product, "4")]))

    responses = await asyncio.gather(*(_return(client, headers, invoice, key=R2) for _ in range(3)))

    assert {r.status_code for r in responses} <= {200, 201}, [r.text for r in responses]
    assert sum(r.status_code == 201 for r in responses) == 1
    assert len({r.json()["number"] for r in responses}) == 1
    assert await balance_of(client, headers, product["id"]) == Decimal("7")
    assert (
        await _count(
            owner_session, "SELECT count(*) FROM sales_returns WHERE tenant_id = :t", t=tenant.id
        )
        == 1
    )


async def test_us2_as7_cashier_cannot_return_with_a_key(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US2-AS7 · US2-TC-08"""
    _, owner, tenant, _ = await seeded_login(client, owner_session)
    product = await stocked_product(client, owner)
    cashier_user = await make_user(owner_session)
    await make_membership(
        owner_session, tenant=tenant, user=cashier_user, role=MembershipRole.CASHIER
    )
    await owner_session.commit()
    cashier = auth_header(await login(client, cashier_user.email, tenant_id=tenant.id))
    invoice = await sell(client, owner, sale_body([line(product, "2")]))
    await _return(client, owner, invoice)

    response = await _return(client, cashier, invoice)

    assert response.status_code == 403
    assert "number" not in response.text


async def test_us2_as8_another_shop_can_use_the_same_key(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US2-AS8 · US2-TC-09 · FR-008"""
    _, mine, _, _ = await seeded_login(client, owner_session, tenant_name="متجري")
    _, theirs, _, _ = await seeded_login(client, owner_session, tenant_name="متجر آخر")
    my_product = await stocked_product(client, mine)
    their_product = await stocked_product(client, theirs)
    my_invoice = await sell(client, mine, sale_body([line(my_product, "2")]))
    their_invoice = await sell(client, theirs, sale_body([line(their_product, "2")]))
    await _return(client, mine, my_invoice)

    response = await _return(client, theirs, their_invoice)

    assert response.status_code == 201, response.text
    assert response.json()["number"] == 1


async def test_us2_edges_replay_after_later_returns_and_refused_first_attempt(
    client: AsyncClient, owner_session: AsyncSession
) -> None:
    """US2 edge cases · US2-TC-10 · FR-010"""
    _, headers, _, _ = await seeded_login(client, owner_session)
    product = await stocked_product(client, headers, quantity="10")
    invoice = await sell(client, headers, sale_body([line(product, "4")]))
    original = (await _return(client, headers, invoice, key=R1)).json()
    await _return(client, headers, invoice, key=None)

    replay = await _return(client, headers, invoice, key=R1)
    too_many = await _return(client, headers, invoice, quantity="9", key=R2)
    corrected = await _return(client, headers, invoice, quantity="1", key=R2)

    assert replay.status_code == 200
    assert replay.json() == original
    assert too_many.status_code == 422
    assert corrected.status_code == 201, corrected.text
