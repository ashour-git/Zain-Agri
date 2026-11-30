# Quickstart: Safe retries for customer payments and sales returns

## API (local)

```powershell
cd apps/api
uv run python migrate.py            # applies 0011 and re-applies grants
uv run pytest tests/test_idempotent_payments_returns.py -q
```

Manual check with any HTTP client (after signing in as owner):

1. `POST /api/v1/customers/{id}/payments` `{"amount": "100", "idempotency_key": "pay-0000000000000001"}` returns 201.
2. The same request again returns 200, and the statement still has one payment line.
3. The same key with `"amount": "150"` returns 422 «هذا الطلب أُرسل من قبل ببيانات مختلفة.»

## Web

```powershell
pnpm --filter web build
pnpm --filter web exec next start -p 3200
```

Open a customer's statement, record a payment, and confirm one «تحصيل» line per payment.
