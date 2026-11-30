# Integration Handoff: v1_001-idempotent-payments-returns_run-01

## What you need to do

**Status:** Ready to integrate · contract changes

- **Frontend:** send an `idempotency_key` with every customer payment and sales return, kept across retries of the same submission (small, 2 calls); regenerate types from Appendix B if you generate them. See §5.
- **AI:** add the optional `idempotency_key` to the two tool schemas, `record_customer_payment` and `create_sales_return`, and reuse it when retrying. See §6.

## 1. Readiness

- Status: `Ready to integrate`
- Consumer impact: `contract changes`
- Jira ticket: None
- API version and how it is selected: URL segment, `/api/v1/...` (unchanged)
- Run: 01 · Date: 2026-11-16 · Previous handoff for this spec: None
- Contract: Appendix B (OpenAPI 3.1, generated from the code) · Live contract URL: none, because production does not serve it
- Blockers: none

## 2. What changed and why

Recording a customer payment and recording a sales return now accept an optional
`idempotency_key`. A request can be retried after a double tap, a lost answer or a network
retry. When the retry carries the same key, the server saves the request once and answers `200`
with the original result instead of writing a second payment or refund. The server refuses a
reused key with different data with `422`. Nothing is breaking. The field is optional, and
requests without it behave as before.

## 3. Change table

| ID | Route / method (before) | Route / method (after) | Change type | Breaking? | Integration action |
|---|---|---|---|---|---|
| EP-001 | POST /api/v1/customers/{customer_id}/payments | POST /api/v1/customers/{customer_id}/payments | Changed — compatible | No | Send `idempotency_key` per payment; treat `200` like `201` |
| EP-002 | POST /api/v1/sales/{invoice_id}/returns | POST /api/v1/sales/{invoice_id}/returns | Changed — compatible | No | Send `idempotency_key` per return; treat `200` like `201` |

## 4. Endpoint details

### EP-001 POST /api/v1/customers/{customer_id}/payments

- Change summary: new optional body field `idempotency_key`; a repeated request answers `200`.
- Request example from the automated tests, before and then after:

```json
{"amount": "100"}
```

```json
{"amount": "100", "idempotency_key": "pay-key-0000000001"}
```

- Response example (unchanged shape; `201` first time, `200` on a replay; values from the tests):

```json
{"id": "<customer id>", "name": "الحاج سيد", "phone": null, "active": true, "balance": "200.00"}
```

| Field | In | Type | Required | Nullable | Enum / format / limits | Change |
|---|---|---|---|---|---|---|
| customer_id | path | uuid | yes | no | | unchanged |
| amount | body | decimal string/number | yes | no | > 0, 2 decimals | unchanged |
| note | body | string | no | yes | ≤ 300 | unchanged |
| idempotency_key | body | string | no | yes | 16 to 80 characters | **added** |

- Validation rules (mirror in forms and agent input checks): key length 16 to 80 when present.

| Status | When | Error body shape | Suggested handling (UI / agent) |
|---|---|---|---|
| 201 | First request with this key (or no key) | `CustomerOut` | Show success |
| 200 | Same key and same data again | `CustomerOut` (current balance) | Show success; nothing new was written |
| 422 `unprocessable` | Same key, different amount/note/customer: message «هذا الطلب أُرسل من قبل ببيانات مختلفة.» | `{"error": {"code", "message", "request_id", "details"}}` | UI: make a new key and resubmit only if the user changed the data. Agent: do not retry with that key |
| 422 `validation_error` | Key shorter than 16 or longer than 80 | error envelope | Fix the key |
| 404 | Customer not found (key is not remembered) | error envelope | Unchanged |

- Pagination, sorting, filtering, defaults: none.
- Side effects and idempotency: one statement line and one audit entry per key. Keys are per shop and kept forever; a key whose first attempt failed is not remembered. A replay returns the customer's balance as it is now.

### EP-002 POST /api/v1/sales/{invoice_id}/returns

- Change summary: new optional body field `idempotency_key`; a repeated request answers `200` with the original return.
- Request example from the automated tests, before and then after:

```json
{"lines": [{"line_id": "<invoice line id>", "quantity": "1"}], "reason": "الزبون رجّع الصنف"}
```

```json
{"lines": [{"line_id": "<invoice line id>", "quantity": "1"}], "reason": "الزبون رجّع الصنف", "idempotency_key": "ret-key-0000000001"}
```

- Response example (unchanged shape; `201` first time, `200` on a replay with identical body):

```json
{"id": "<return id>", "number": 1, "total": "25.00", "credit_reduction": "0.00", "cash_refund": "25.00"}
```

| Field | In | Type | Required | Nullable | Enum / format / limits | Change |
|---|---|---|---|---|---|---|
| invoice_id | path | uuid | yes | no | | unchanged |
| lines[].line_id | body | uuid | yes | no | 1–200 lines | unchanged |
| lines[].quantity | body | decimal | yes | no | > 0, 4 decimals | unchanged |
| reason | body | string | yes | no | 3–300 | unchanged |
| idempotency_key | body | string | no | yes | 16 to 80 characters | **added** |

| Status | When | Error body shape | Suggested handling (UI / agent) |
|---|---|---|---|
| 201 | First request with this key (or no key) | `ReturnOut` | Show the return number and cash to hand back |
| 200 | Same key and same data again | `ReturnOut` of the original return | Show it as success; no second refund |
| 422 `unprocessable` | Same key, different lines/reason/invoice | error envelope | As EP-001 |
| 403 | Role without returns (cashier) | error envelope | Unchanged |

- Side effects and idempotency: one return number, one stock movement per batch, at most one statement line, one audit entry per key.

## 5. Frontend integration

- Types/client: add the optional `idempotency_key` to the two request types (or regenerate from Appendix B).
- Where to call: unchanged.
- Auth, tokens, headers: unchanged.
- UI-affecting behavior: a retried submission now succeeds with `200` instead of creating a duplicate.
- Checklist:
  1. Create a key when the user submits, for example `pay-` or `ret-` followed by `crypto.randomUUID()`.
  2. Reuse the same key if the same data is submitted again after an error or timeout.
  3. Create a new key when the data changed or after a success.
  4. Treat `200` like `201`.

The ZAIN AGRI web app already does this in the payment dialog and the return dialog.

## 6. AI integration

```json
{
  "name": "record_customer_payment",
  "description": "Record money a credit customer paid. Lowers what they owe. Safe to retry with the same idempotency_key.",
  "input_schema": {
    "type": "object",
    "required": ["customer_id", "amount"],
    "properties": {
      "customer_id": {"type": "string", "format": "uuid"},
      "amount": {"type": "string", "description": "Positive amount in EGP, 2 decimals"},
      "note": {"type": ["string", "null"], "maxLength": 300},
      "idempotency_key": {"type": ["string", "null"], "minLength": 16, "maxLength": 80}
    }
  },
  "output_schema": {"$ref": "#/components/schemas/CustomerOut"}
}
```

```json
{
  "name": "create_sales_return",
  "description": "Record goods returned on an invoice: stock goes back, the value comes off the customer's debt first and the rest is cash to hand back. Needs owner/manager. Safe to retry with the same idempotency_key.",
  "input_schema": {
    "type": "object",
    "required": ["invoice_id", "lines", "reason"],
    "properties": {
      "invoice_id": {"type": "string", "format": "uuid"},
      "lines": {"type": "array", "minItems": 1, "maxItems": 200, "items": {"type": "object", "required": ["line_id", "quantity"], "properties": {"line_id": {"type": "string", "format": "uuid"}, "quantity": {"type": "string"}}}},
      "reason": {"type": "string", "minLength": 3, "maxLength": 300},
      "idempotency_key": {"type": ["string", "null"], "minLength": 16, "maxLength": 80}
    }
  },
  "output_schema": {"$ref": "#/components/schemas/ReturnOut"}
}
```

- Agent semantics: both create money records; confirm with the user before calling. With a key, retry on timeouts, 429, and 503 using the same key; never retry a 422 or 403.
- Prompt or tool-description text to update: mention "safe to retry with the same idempotency_key".
- Checklist:
  1. Generate one key per user intent and keep it across retries.
  2. Treat `200` as success.

## 7. Auth and configuration

No change.

## 8. Rollout

- Where the API is served: https://zain-agri.vercel.app, the same origin as the web app.
- Deployment check: the API exposes no build id. Send the same payment twice with one key and expect `200` on the second. The API before this change answers `201` twice.
- When to integrate: after the backend deploys with database migration `0011_idempotent_payments_returns`. Sending the field earlier is harmless but gives no protection, because the old API ignores unknown fields.
- Rollback for consumers: none needed. Stop sending the field to get the old behaviour.
- Old version: still served unchanged (same `/api/v1`).

## 9. Open issues

- A replayed payment returns the customer's current balance, not the balance right after the original payment.
- Customer corrections (`POST /api/v1/customers/{customer_id}/corrections`) do not take a key yet.

## 10. Announcement (ready to paste)

Payments and returns are now safe to retry. `POST /api/v1/customers/{id}/payments` and
`POST /api/v1/sales/{id}/returns` accept an optional `idempotency_key` of 16 to 80 characters.
The same key with the same data answers `200` with the original result and writes nothing new.
The same key with different data answers `422`. The change is not breaking. Action: send one
key per submission and reuse it on retries. The handoff is attached.
Integrate with `/integrate-api-handoff specs/001-idempotent-payments-returns/handoff/v1_001-idempotent-payments-returns_run-01.md` (integrate-api-handoff plugin).

## Appendix A. Manifest

<!-- handoff:manifest:begin -->
```json
{
  "schemaVersion": 1,
  "handoff": "v1_001-idempotent-payments-returns_run-01",
  "specId": "001-idempotent-payments-returns",
  "ticket": null,
  "run": "01",
  "createdAt": "2026-11-16",
  "status": "Ready to integrate",
  "consumerImpact": "contract changes",
  "runType": "change",
  "sourceVersion": "v1",
  "targetVersion": "v1",
  "versionSelection": {
    "mechanism": "url-segment",
    "example": "/api/v1/customers/{customer_id}/payments"
  },
  "versionScope": "listed-routes",
  "serviceMove": null,
  "previousHandoff": null,
  "contractAfter": {
    "format": "openapi-3.1",
    "files": [
      "openapi.json"
    ],
    "eventContracts": [],
    "liveUrl": null
  },
  "deploymentCheck": {
    "build": "None available (GET /health returns 200 without a build id)",
    "servesTargetVersion": "POST /api/v1/customers/{customer_id}/payments twice with the same idempotency_key: the second answer is 200 and the statement has one payment"
  },
  "changes": [
    {
      "id": "EP-001",
      "method": "POST",
      "routeBefore": "/api/v1/customers/{customer_id}/payments",
      "routeAfter": "/api/v1/customers/{customer_id}/payments",
      "changeType": "Changed — compatible",
      "breaking": "No",
      "operationIdAfter": "record_payment_api_v1_customers__customer_id__payments_post"
    },
    {
      "id": "EP-002",
      "method": "POST",
      "routeBefore": "/api/v1/sales/{invoice_id}/returns",
      "routeAfter": "/api/v1/sales/{invoice_id}/returns",
      "changeType": "Changed — compatible",
      "breaking": "No",
      "operationIdAfter": "create_return_api_v1_sales__invoice_id__returns_post"
    }
  ]
}
```
<!-- handoff:manifest:end -->

## Appendix B. Contract

<!-- handoff:contract-after:begin name=openapi.json -->
````json
{
  "components": {
    "schemas": {
      "AdjustmentOut": {
        "properties": {
          "balance_after": {
            "title": "Balance After",
            "type": "string"
          },
          "balance_before": {
            "title": "Balance Before",
            "type": "string"
          },
          "movement": {
            "$ref": "#/components/schemas/MovementOut"
          }
        },
        "required": [
          "movement",
          "balance_before",
          "balance_after"
        ],
        "title": "AdjustmentOut",
        "type": "object"
      },
      "AdjustmentRequest": {
        "properties": {
          "batch_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Batch Id"
          },
          "movement_type": {
            "$ref": "#/components/schemas/StockMovementType"
          },
          "product_id": {
            "format": "uuid",
            "title": "Product Id",
            "type": "string"
          },
          "quantity": {
            "anyOf": [
              {
                "exclusiveMinimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              }
            ],
            "title": "Quantity"
          },
          "reason": {
            "maxLength": 500,
            "minLength": 3,
            "title": "Reason",
            "type": "string"
          },
          "unit_cost": {
            "anyOf": [
              {
                "minimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Unit Cost"
          },
          "unit_id": {
            "format": "uuid",
            "title": "Unit Id",
            "type": "string"
          }
        },
        "required": [
          "product_id",
          "movement_type",
          "quantity",
          "unit_id",
          "reason"
        ],
        "title": "AdjustmentRequest",
        "type": "object"
      },
      "AnalyzeOut": {
        "properties": {
          "assistant_available": {
            "title": "Assistant Available",
            "type": "boolean"
          },
          "assistant_used": {
            "title": "Assistant Used",
            "type": "boolean"
          },
          "columns": {
            "items": {
              "$ref": "#/components/schemas/ColumnOut"
            },
            "title": "Columns",
            "type": "array"
          },
          "first_data_row": {
            "title": "First Data Row",
            "type": "integer"
          },
          "header_row": {
            "title": "Header Row",
            "type": "integer"
          },
          "rows": {
            "items": {
              "items": {
                "type": "string"
              },
              "type": "array"
            },
            "title": "Rows",
            "type": "array"
          },
          "sheet": {
            "title": "Sheet",
            "type": "string"
          },
          "sheet_names": {
            "items": {
              "type": "string"
            },
            "title": "Sheet Names",
            "type": "array"
          }
        },
        "required": [
          "sheet_names",
          "sheet",
          "header_row",
          "first_data_row",
          "columns",
          "rows",
          "assistant_available",
          "assistant_used"
        ],
        "title": "AnalyzeOut",
        "type": "object"
      },
      "ApplyOut": {
        "properties": {
          "corrections": {
            "title": "Corrections",
            "type": "integer"
          }
        },
        "required": [
          "corrections"
        ],
        "title": "ApplyOut",
        "type": "object"
      },
      "AuditListOut": {
        "properties": {
          "items": {
            "items": {
              "$ref": "#/components/schemas/AuditLogOut"
            },
            "title": "Items",
            "type": "array"
          },
          "page": {
            "title": "Page",
            "type": "integer"
          },
          "page_size": {
            "title": "Page Size",
            "type": "integer"
          },
          "total": {
            "title": "Total",
            "type": "integer"
          }
        },
        "required": [
          "items",
          "total",
          "page",
          "page_size"
        ],
        "title": "AuditListOut",
        "type": "object"
      },
      "AuditLogOut": {
        "properties": {
          "action": {
            "title": "Action",
            "type": "string"
          },
          "actor_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Actor Id"
          },
          "actor_name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Actor Name"
          },
          "after_state": {
            "anyOf": [
              {
                "additionalProperties": true,
                "type": "object"
              },
              {
                "type": "null"
              }
            ],
            "title": "After State"
          },
          "before_state": {
            "anyOf": [
              {
                "additionalProperties": true,
                "type": "object"
              },
              {
                "type": "null"
              }
            ],
            "title": "Before State"
          },
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "entity_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Entity Id"
          },
          "entity_type": {
            "title": "Entity Type",
            "type": "string"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "meta": {
            "anyOf": [
              {
                "additionalProperties": true,
                "type": "object"
              },
              {
                "type": "null"
              }
            ],
            "title": "Meta"
          }
        },
        "required": [
          "id",
          "actor_id",
          "actor_name",
          "action",
          "entity_type",
          "entity_id",
          "before_state",
          "after_state",
          "meta",
          "created_at"
        ],
        "title": "AuditLogOut",
        "type": "object"
      },
      "BackupSettingsIn": {
        "properties": {
          "email": {
            "format": "email",
            "title": "Email",
            "type": "string"
          }
        },
        "required": [
          "email"
        ],
        "title": "BackupSettingsIn",
        "type": "object"
      },
      "BackupStatus": {
        "enum": [
          "pending",
          "active",
          "stopped"
        ],
        "title": "BackupStatus",
        "type": "string"
      },
      "BackupStatusOut": {
        "properties": {
          "consecutive_failures": {
            "title": "Consecutive Failures",
            "type": "integer"
          },
          "email": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Email"
          },
          "last_error_ar": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Last Error Ar"
          },
          "last_sent_at": {
            "anyOf": [
              {
                "format": "date-time",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Last Sent At"
          },
          "mail_configured": {
            "title": "Mail Configured",
            "type": "boolean"
          },
          "manual_sends_left": {
            "title": "Manual Sends Left",
            "type": "integer"
          },
          "status": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/BackupStatus"
              },
              {
                "type": "null"
              }
            ]
          }
        },
        "required": [
          "email",
          "status",
          "last_sent_at",
          "last_error_ar",
          "consecutive_failures",
          "manual_sends_left",
          "mail_configured"
        ],
        "title": "BackupStatusOut",
        "type": "object"
      },
      "BatchCreate": {
        "properties": {
          "batch_number": {
            "maxLength": 80,
            "minLength": 1,
            "title": "Batch Number",
            "type": "string"
          },
          "expiry_date": {
            "anyOf": [
              {
                "format": "date",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Expiry Date"
          },
          "product_id": {
            "format": "uuid",
            "title": "Product Id",
            "type": "string"
          }
        },
        "required": [
          "product_id",
          "batch_number"
        ],
        "title": "BatchCreate",
        "type": "object"
      },
      "BatchDrawOut": {
        "properties": {
          "base_quantity": {
            "title": "Base Quantity",
            "type": "string"
          },
          "batch_id": {
            "format": "uuid",
            "title": "Batch Id",
            "type": "string"
          },
          "batch_number": {
            "title": "Batch Number",
            "type": "string"
          }
        },
        "required": [
          "batch_id",
          "batch_number",
          "base_quantity"
        ],
        "title": "BatchDrawOut",
        "type": "object"
      },
      "BatchListOut": {
        "properties": {
          "items": {
            "items": {
              "$ref": "#/components/schemas/BatchOut"
            },
            "title": "Items",
            "type": "array"
          },
          "page": {
            "title": "Page",
            "type": "integer"
          },
          "page_size": {
            "title": "Page Size",
            "type": "integer"
          },
          "total": {
            "title": "Total",
            "type": "integer"
          }
        },
        "required": [
          "items",
          "total",
          "page",
          "page_size"
        ],
        "title": "BatchListOut",
        "type": "object"
      },
      "BatchOut": {
        "properties": {
          "batch_number": {
            "title": "Batch Number",
            "type": "string"
          },
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "expiry_date": {
            "anyOf": [
              {
                "format": "date",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Expiry Date"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "product_id": {
            "format": "uuid",
            "title": "Product Id",
            "type": "string"
          },
          "product_name_ar": {
            "title": "Product Name Ar",
            "type": "string"
          },
          "quantity": {
            "title": "Quantity",
            "type": "string"
          }
        },
        "required": [
          "id",
          "product_id",
          "product_name_ar",
          "batch_number",
          "expiry_date",
          "quantity",
          "created_at"
        ],
        "title": "BatchOut",
        "type": "object"
      },
      "BrandCreate": {
        "properties": {
          "name": {
            "maxLength": 120,
            "minLength": 1,
            "title": "Name",
            "type": "string"
          },
          "name_ar": {
            "anyOf": [
              {
                "maxLength": 120,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name Ar"
          }
        },
        "required": [
          "name"
        ],
        "title": "BrandCreate",
        "type": "object"
      },
      "BrandOut": {
        "properties": {
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "name": {
            "title": "Name",
            "type": "string"
          },
          "name_ar": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name Ar"
          }
        },
        "required": [
          "id",
          "name",
          "name_ar",
          "created_at"
        ],
        "title": "BrandOut",
        "type": "object"
      },
      "CategoryCreate": {
        "properties": {
          "name": {
            "maxLength": 120,
            "minLength": 1,
            "title": "Name",
            "type": "string"
          },
          "name_ar": {
            "anyOf": [
              {
                "maxLength": 120,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name Ar"
          },
          "parent_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Parent Id"
          }
        },
        "required": [
          "name"
        ],
        "title": "CategoryCreate",
        "type": "object"
      },
      "CategoryOut": {
        "properties": {
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "name": {
            "title": "Name",
            "type": "string"
          },
          "name_ar": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name Ar"
          },
          "parent_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Parent Id"
          }
        },
        "required": [
          "id",
          "name",
          "name_ar",
          "parent_id",
          "created_at"
        ],
        "title": "CategoryOut",
        "type": "object"
      },
      "CategoryUpdate": {
        "properties": {
          "name": {
            "anyOf": [
              {
                "maxLength": 120,
                "minLength": 1,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name"
          },
          "name_ar": {
            "anyOf": [
              {
                "maxLength": 120,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name Ar"
          },
          "parent_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Parent Id"
          }
        },
        "title": "CategoryUpdate",
        "type": "object"
      },
      "ChatIn": {
        "properties": {
          "messages": {
            "items": {
              "$ref": "#/components/schemas/TurnIn"
            },
            "maxItems": 50,
            "minItems": 1,
            "title": "Messages",
            "type": "array"
          }
        },
        "required": [
          "messages"
        ],
        "title": "ChatIn",
        "type": "object"
      },
      "ChatOut": {
        "properties": {
          "remaining_today": {
            "title": "Remaining Today",
            "type": "integer"
          },
          "reply": {
            "title": "Reply",
            "type": "string"
          },
          "sources": {
            "items": {
              "$ref": "#/components/schemas/SourceOut"
            },
            "title": "Sources",
            "type": "array"
          }
        },
        "required": [
          "reply",
          "sources",
          "remaining_today"
        ],
        "title": "ChatOut",
        "type": "object"
      },
      "ColumnOut": {
        "properties": {
          "field": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Field"
          },
          "header": {
            "title": "Header",
            "type": "string"
          },
          "index": {
            "title": "Index",
            "type": "integer"
          },
          "samples": {
            "items": {
              "type": "string"
            },
            "title": "Samples",
            "type": "array"
          },
          "source": {
            "anyOf": [
              {
                "enum": [
                  "rules",
                  "ai"
                ],
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Source"
          }
        },
        "required": [
          "index",
          "header",
          "samples",
          "field",
          "source"
        ],
        "title": "ColumnOut",
        "type": "object"
      },
      "CommitOut": {
        "properties": {
          "created": {
            "title": "Created",
            "type": "integer"
          },
          "new_brands": {
            "title": "New Brands",
            "type": "integer"
          },
          "new_categories": {
            "title": "New Categories",
            "type": "integer"
          },
          "opening_balances": {
            "title": "Opening Balances",
            "type": "integer"
          },
          "skipped": {
            "title": "Skipped",
            "type": "integer"
          }
        },
        "required": [
          "created",
          "skipped",
          "opening_balances",
          "new_categories",
          "new_brands"
        ],
        "title": "CommitOut",
        "type": "object"
      },
      "ConfirmIn": {
        "properties": {
          "token": {
            "maxLength": 200,
            "minLength": 20,
            "title": "Token",
            "type": "string"
          }
        },
        "required": [
          "token"
        ],
        "title": "ConfirmIn",
        "type": "object"
      },
      "ConversionCreate": {
        "properties": {
          "factor": {
            "anyOf": [
              {
                "exclusiveMinimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              }
            ],
            "title": "Factor"
          },
          "from_unit_id": {
            "format": "uuid",
            "title": "From Unit Id",
            "type": "string"
          },
          "to_unit_id": {
            "format": "uuid",
            "title": "To Unit Id",
            "type": "string"
          }
        },
        "required": [
          "from_unit_id",
          "to_unit_id",
          "factor"
        ],
        "title": "ConversionCreate",
        "type": "object"
      },
      "ConversionOut": {
        "properties": {
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "factor": {
            "title": "Factor",
            "type": "string"
          },
          "from_unit_code": {
            "title": "From Unit Code",
            "type": "string"
          },
          "from_unit_id": {
            "format": "uuid",
            "title": "From Unit Id",
            "type": "string"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "product_id": {
            "format": "uuid",
            "title": "Product Id",
            "type": "string"
          },
          "to_unit_code": {
            "title": "To Unit Code",
            "type": "string"
          },
          "to_unit_id": {
            "format": "uuid",
            "title": "To Unit Id",
            "type": "string"
          }
        },
        "required": [
          "id",
          "product_id",
          "from_unit_id",
          "to_unit_id",
          "from_unit_code",
          "to_unit_code",
          "factor",
          "created_at"
        ],
        "title": "ConversionOut",
        "type": "object"
      },
      "CorrectionIn": {
        "properties": {
          "amount": {
            "anyOf": [
              {
                "type": "number"
              },
              {
                "type": "string"
              }
            ],
            "title": "Amount"
          },
          "reason": {
            "maxLength": 300,
            "minLength": 3,
            "title": "Reason",
            "type": "string"
          }
        },
        "required": [
          "amount",
          "reason"
        ],
        "title": "CorrectionIn",
        "type": "object"
      },
      "CreateTenantRequest": {
        "properties": {
          "name": {
            "maxLength": 200,
            "minLength": 2,
            "title": "Name",
            "type": "string"
          }
        },
        "required": [
          "name"
        ],
        "title": "CreateTenantRequest",
        "type": "object"
      },
      "CreateTenantResponse": {
        "properties": {
          "access_token": {
            "title": "Access Token",
            "type": "string"
          },
          "expires_in": {
            "title": "Expires In",
            "type": "integer"
          },
          "permissions": {
            "items": {
              "$ref": "#/components/schemas/Permission"
            },
            "title": "Permissions",
            "type": "array"
          },
          "role": {
            "$ref": "#/components/schemas/MembershipRole"
          },
          "tenant": {
            "$ref": "#/components/schemas/TenantOut"
          },
          "token_type": {
            "default": "bearer",
            "title": "Token Type",
            "type": "string"
          }
        },
        "required": [
          "tenant",
          "role",
          "access_token",
          "expires_in",
          "permissions"
        ],
        "title": "CreateTenantResponse",
        "type": "object"
      },
      "CustomerCreate": {
        "properties": {
          "name": {
            "maxLength": 120,
            "minLength": 1,
            "title": "Name",
            "type": "string"
          },
          "opening_balance": {
            "anyOf": [
              {
                "type": "number"
              },
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Opening Balance"
          },
          "phone": {
            "anyOf": [
              {
                "maxLength": 30,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Phone"
          }
        },
        "required": [
          "name"
        ],
        "title": "CustomerCreate",
        "type": "object"
      },
      "CustomerListOut": {
        "properties": {
          "items": {
            "items": {
              "$ref": "#/components/schemas/CustomerOut"
            },
            "title": "Items",
            "type": "array"
          },
          "page": {
            "title": "Page",
            "type": "integer"
          },
          "page_size": {
            "title": "Page Size",
            "type": "integer"
          },
          "total": {
            "title": "Total",
            "type": "integer"
          }
        },
        "required": [
          "items",
          "total",
          "page",
          "page_size"
        ],
        "title": "CustomerListOut",
        "type": "object"
      },
      "CustomerOut": {
        "properties": {
          "active": {
            "title": "Active",
            "type": "boolean"
          },
          "balance": {
            "title": "Balance",
            "type": "string"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "name": {
            "title": "Name",
            "type": "string"
          },
          "phone": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Phone"
          }
        },
        "required": [
          "id",
          "name",
          "phone",
          "active",
          "balance"
        ],
        "title": "CustomerOut",
        "type": "object"
      },
      "CustomerRef": {
        "properties": {
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "name": {
            "title": "Name",
            "type": "string"
          },
          "phone": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Phone"
          }
        },
        "required": [
          "id",
          "name",
          "phone"
        ],
        "title": "CustomerRef",
        "type": "object"
      },
      "CustomerUpdate": {
        "properties": {
          "active": {
            "anyOf": [
              {
                "type": "boolean"
              },
              {
                "type": "null"
              }
            ],
            "title": "Active"
          },
          "name": {
            "anyOf": [
              {
                "maxLength": 120,
                "minLength": 1,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name"
          },
          "phone": {
            "anyOf": [
              {
                "maxLength": 30,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Phone"
          }
        },
        "title": "CustomerUpdate",
        "type": "object"
      },
      "HTTPValidationError": {
        "properties": {
          "detail": {
            "items": {
              "$ref": "#/components/schemas/ValidationError"
            },
            "title": "Detail",
            "type": "array"
          }
        },
        "title": "HTTPValidationError",
        "type": "object"
      },
      "ImportRequest": {
        "properties": {
          "create_brands": {
            "default": true,
            "title": "Create Brands",
            "type": "boolean"
          },
          "create_categories": {
            "default": true,
            "title": "Create Categories",
            "type": "boolean"
          },
          "default_unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Default Unit Id"
          },
          "first_row_number": {
            "default": 2,
            "minimum": 1.0,
            "title": "First Row Number",
            "type": "integer"
          },
          "mapping": {
            "additionalProperties": {
              "type": "string"
            },
            "title": "Mapping",
            "type": "object"
          },
          "rows": {
            "items": {
              "items": {
                "type": "string"
              },
              "type": "array"
            },
            "title": "Rows",
            "type": "array"
          },
          "skip_errors": {
            "default": false,
            "title": "Skip Errors",
            "type": "boolean"
          }
        },
        "required": [
          "mapping",
          "rows"
        ],
        "title": "ImportRequest",
        "type": "object"
      },
      "InventoryDetailOut": {
        "properties": {
          "batches": {
            "items": {
              "$ref": "#/components/schemas/BatchOut"
            },
            "title": "Batches",
            "type": "array"
          },
          "movements": {
            "items": {
              "$ref": "#/components/schemas/MovementOut"
            },
            "title": "Movements",
            "type": "array"
          },
          "product": {
            "$ref": "#/components/schemas/InventoryItemOut"
          }
        },
        "required": [
          "product",
          "batches",
          "movements"
        ],
        "title": "InventoryDetailOut",
        "type": "object"
      },
      "InventoryItemOut": {
        "properties": {
          "base_unit_code": {
            "title": "Base Unit Code",
            "type": "string"
          },
          "base_unit_id": {
            "format": "uuid",
            "title": "Base Unit Id",
            "type": "string"
          },
          "base_unit_name_ar": {
            "title": "Base Unit Name Ar",
            "type": "string"
          },
          "category_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Category Id"
          },
          "category_name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Category Name"
          },
          "minimum_stock": {
            "title": "Minimum Stock",
            "type": "string"
          },
          "name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name"
          },
          "name_ar": {
            "title": "Name Ar",
            "type": "string"
          },
          "product_id": {
            "format": "uuid",
            "title": "Product Id",
            "type": "string"
          },
          "product_status": {
            "$ref": "#/components/schemas/ProductStatus"
          },
          "quantity": {
            "title": "Quantity",
            "type": "string"
          },
          "sale_price": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sale Price"
          },
          "sku": {
            "title": "Sku",
            "type": "string"
          },
          "stock_status": {
            "enum": [
              "out",
              "low",
              "ok"
            ],
            "title": "Stock Status",
            "type": "string"
          },
          "tracks_batches": {
            "title": "Tracks Batches",
            "type": "boolean"
          },
          "updated_at": {
            "anyOf": [
              {
                "format": "date-time",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Updated At"
          }
        },
        "required": [
          "product_id",
          "sku",
          "name_ar",
          "name",
          "category_id",
          "category_name",
          "base_unit_id",
          "base_unit_code",
          "base_unit_name_ar",
          "quantity",
          "minimum_stock",
          "stock_status",
          "tracks_batches",
          "product_status",
          "sale_price",
          "updated_at"
        ],
        "title": "InventoryItemOut",
        "type": "object"
      },
      "InventoryListOut": {
        "properties": {
          "items": {
            "items": {
              "$ref": "#/components/schemas/InventoryItemOut"
            },
            "title": "Items",
            "type": "array"
          },
          "page": {
            "title": "Page",
            "type": "integer"
          },
          "page_size": {
            "title": "Page Size",
            "type": "integer"
          },
          "total": {
            "title": "Total",
            "type": "integer"
          }
        },
        "required": [
          "items",
          "total",
          "page",
          "page_size"
        ],
        "title": "InventoryListOut",
        "type": "object"
      },
      "LedgerKind": {
        "enum": [
          "opening",
          "invoice",
          "payment",
          "return",
          "correction"
        ],
        "title": "LedgerKind",
        "type": "string"
      },
      "LineCount": {
        "properties": {
          "quantity": {
            "anyOf": [
              {
                "minimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              }
            ],
            "title": "Quantity"
          },
          "shortage_reason": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/ShortageReason"
              },
              {
                "type": "null"
              }
            ]
          },
          "unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Unit Id"
          }
        },
        "required": [
          "quantity"
        ],
        "title": "LineCount",
        "type": "object"
      },
      "LineListOut": {
        "properties": {
          "items": {
            "items": {
              "$ref": "#/components/schemas/LineOut"
            },
            "title": "Items",
            "type": "array"
          },
          "page": {
            "title": "Page",
            "type": "integer"
          },
          "page_size": {
            "title": "Page Size",
            "type": "integer"
          },
          "total": {
            "title": "Total",
            "type": "integer"
          }
        },
        "required": [
          "items",
          "total",
          "page",
          "page_size"
        ],
        "title": "LineListOut",
        "type": "object"
      },
      "LineOut": {
        "properties": {
          "barcode": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Barcode"
          },
          "base_unit_id": {
            "format": "uuid",
            "title": "Base Unit Id",
            "type": "string"
          },
          "base_unit_name_ar": {
            "title": "Base Unit Name Ar",
            "type": "string"
          },
          "batch_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Batch Id"
          },
          "batch_number": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Batch Number"
          },
          "counted_base_quantity": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Counted Base Quantity"
          },
          "counted_quantity": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Counted Quantity"
          },
          "counted_unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Counted Unit Id"
          },
          "line_id": {
            "format": "uuid",
            "title": "Line Id",
            "type": "string"
          },
          "name_ar": {
            "title": "Name Ar",
            "type": "string"
          },
          "product_id": {
            "format": "uuid",
            "title": "Product Id",
            "type": "string"
          },
          "shortage_reason": {
            "$ref": "#/components/schemas/ShortageReason"
          },
          "sku": {
            "title": "Sku",
            "type": "string"
          },
          "system_quantity": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "System Quantity"
          }
        },
        "required": [
          "line_id",
          "product_id",
          "sku",
          "barcode",
          "name_ar",
          "batch_id",
          "batch_number",
          "base_unit_id",
          "base_unit_name_ar",
          "counted_quantity",
          "counted_unit_id",
          "counted_base_quantity",
          "system_quantity",
          "shortage_reason"
        ],
        "title": "LineOut",
        "type": "object"
      },
      "LoginRequest": {
        "properties": {
          "email": {
            "format": "email",
            "title": "Email",
            "type": "string"
          },
          "password": {
            "maxLength": 128,
            "minLength": 1,
            "title": "Password",
            "type": "string"
          },
          "tenant_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Tenant Id"
          }
        },
        "required": [
          "email",
          "password"
        ],
        "title": "LoginRequest",
        "type": "object"
      },
      "MeResponse": {
        "properties": {
          "permissions": {
            "default": [],
            "items": {
              "$ref": "#/components/schemas/Permission"
            },
            "title": "Permissions",
            "type": "array"
          },
          "requires_tenant_selection": {
            "default": false,
            "title": "Requires Tenant Selection",
            "type": "boolean"
          },
          "role": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/MembershipRole"
              },
              {
                "type": "null"
              }
            ]
          },
          "tenant": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/TenantOut"
              },
              {
                "type": "null"
              }
            ]
          },
          "tenants": {
            "default": [],
            "items": {
              "$ref": "#/components/schemas/TenantMembershipOut"
            },
            "title": "Tenants",
            "type": "array"
          },
          "user": {
            "$ref": "#/components/schemas/UserOut"
          }
        },
        "required": [
          "user"
        ],
        "title": "MeResponse",
        "type": "object"
      },
      "MembershipRole": {
        "description": "Tenant-scoped role. Permissions are derived in app.modules.authorization.",
        "enum": [
          "owner",
          "manager",
          "cashier",
          "inventory_manager"
        ],
        "title": "MembershipRole",
        "type": "string"
      },
      "MembershipStatus": {
        "enum": [
          "active",
          "invited",
          "suspended"
        ],
        "title": "MembershipStatus",
        "type": "string"
      },
      "MovementListOut": {
        "properties": {
          "items": {
            "items": {
              "$ref": "#/components/schemas/MovementOut"
            },
            "title": "Items",
            "type": "array"
          },
          "page": {
            "title": "Page",
            "type": "integer"
          },
          "page_size": {
            "title": "Page Size",
            "type": "integer"
          },
          "total": {
            "title": "Total",
            "type": "integer"
          }
        },
        "required": [
          "items",
          "total",
          "page",
          "page_size"
        ],
        "title": "MovementListOut",
        "type": "object"
      },
      "MovementOut": {
        "properties": {
          "base_quantity": {
            "title": "Base Quantity",
            "type": "string"
          },
          "batch_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Batch Id"
          },
          "batch_number": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Batch Number"
          },
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "created_by": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Created By"
          },
          "created_by_name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Created By Name"
          },
          "direction": {
            "enum": [
              "in",
              "out"
            ],
            "title": "Direction",
            "type": "string"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "movement_type": {
            "$ref": "#/components/schemas/StockMovementType"
          },
          "notes": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Notes"
          },
          "product_id": {
            "format": "uuid",
            "title": "Product Id",
            "type": "string"
          },
          "product_name_ar": {
            "title": "Product Name Ar",
            "type": "string"
          },
          "quantity": {
            "title": "Quantity",
            "type": "string"
          },
          "unit_code": {
            "title": "Unit Code",
            "type": "string"
          },
          "unit_cost": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Unit Cost"
          },
          "unit_id": {
            "format": "uuid",
            "title": "Unit Id",
            "type": "string"
          },
          "unit_name_ar": {
            "title": "Unit Name Ar",
            "type": "string"
          }
        },
        "required": [
          "id",
          "product_id",
          "product_name_ar",
          "batch_id",
          "batch_number",
          "movement_type",
          "direction",
          "quantity",
          "unit_id",
          "unit_code",
          "unit_name_ar",
          "base_quantity",
          "unit_cost",
          "notes",
          "created_by",
          "created_by_name",
          "created_at"
        ],
        "title": "MovementOut",
        "type": "object"
      },
      "PasswordResetConfirm": {
        "properties": {
          "new_password": {
            "maxLength": 200,
            "title": "New Password",
            "type": "string"
          },
          "token": {
            "maxLength": 200,
            "minLength": 20,
            "title": "Token",
            "type": "string"
          }
        },
        "required": [
          "token",
          "new_password"
        ],
        "title": "PasswordResetConfirm",
        "type": "object"
      },
      "PasswordResetRequest": {
        "properties": {
          "email": {
            "format": "email",
            "title": "Email",
            "type": "string"
          }
        },
        "required": [
          "email"
        ],
        "title": "PasswordResetRequest",
        "type": "object"
      },
      "PaymentIn": {
        "properties": {
          "amount": {
            "anyOf": [
              {
                "exclusiveMinimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              }
            ],
            "title": "Amount"
          },
          "idempotency_key": {
            "anyOf": [
              {
                "maxLength": 80,
                "minLength": 16,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Idempotency Key"
          },
          "note": {
            "anyOf": [
              {
                "maxLength": 300,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Note"
          }
        },
        "required": [
          "amount"
        ],
        "title": "PaymentIn",
        "type": "object"
      },
      "Permission": {
        "enum": [
          "tenant.settings.manage",
          "users.manage",
          "finance.view",
          "products.read",
          "products.create",
          "products.update",
          "products.archive",
          "categories.manage",
          "inventory.read",
          "inventory.adjust",
          "inventory.view_cost",
          "batches.manage",
          "audit.read",
          "sales.operate",
          "sales.refund",
          "sales.discount",
          "customers.adjust",
          "purchases.manage",
          "reports.view"
        ],
        "title": "Permission",
        "type": "string"
      },
      "PreviewCounts": {
        "properties": {
          "create": {
            "title": "Create",
            "type": "integer"
          },
          "error": {
            "title": "Error",
            "type": "integer"
          },
          "skip": {
            "title": "Skip",
            "type": "integer"
          }
        },
        "required": [
          "create",
          "skip",
          "error"
        ],
        "title": "PreviewCounts",
        "type": "object"
      },
      "PreviewOut": {
        "properties": {
          "counts": {
            "$ref": "#/components/schemas/PreviewCounts"
          },
          "ignored_blank": {
            "title": "Ignored Blank",
            "type": "integer"
          },
          "new_brands": {
            "items": {
              "type": "string"
            },
            "title": "New Brands",
            "type": "array"
          },
          "new_categories": {
            "items": {
              "type": "string"
            },
            "title": "New Categories",
            "type": "array"
          },
          "notices": {
            "items": {
              "type": "string"
            },
            "title": "Notices",
            "type": "array"
          },
          "rows": {
            "items": {
              "$ref": "#/components/schemas/PreviewRow"
            },
            "title": "Rows",
            "type": "array"
          }
        },
        "required": [
          "counts",
          "ignored_blank",
          "rows",
          "new_categories",
          "new_brands",
          "notices"
        ],
        "title": "PreviewOut",
        "type": "object"
      },
      "PreviewRow": {
        "properties": {
          "name_ar": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name Ar"
          },
          "quantity": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Quantity"
          },
          "reason_ar": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Reason Ar"
          },
          "row_number": {
            "title": "Row Number",
            "type": "integer"
          },
          "sale_price": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sale Price"
          },
          "sku": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sku"
          },
          "status": {
            "enum": [
              "create",
              "skip",
              "error"
            ],
            "title": "Status",
            "type": "string"
          },
          "unit_name_ar": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Unit Name Ar"
          },
          "warnings": {
            "items": {
              "type": "string"
            },
            "title": "Warnings",
            "type": "array"
          }
        },
        "required": [
          "row_number",
          "status",
          "reason_ar",
          "warnings",
          "name_ar",
          "sku",
          "unit_name_ar",
          "quantity",
          "sale_price"
        ],
        "title": "PreviewRow",
        "type": "object"
      },
      "ProductCreate": {
        "properties": {
          "barcode": {
            "anyOf": [
              {
                "maxLength": 64,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Barcode"
          },
          "base_unit_id": {
            "default": "0192f000-0000-4000-8000-000000000001",
            "format": "uuid",
            "title": "Base Unit Id",
            "type": "string"
          },
          "brand_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Brand Id"
          },
          "category_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Category Id"
          },
          "cost_price": {
            "anyOf": [
              {
                "minimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Cost Price"
          },
          "description": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Description"
          },
          "minimum_stock": {
            "anyOf": [
              {
                "minimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              }
            ],
            "default": "0",
            "title": "Minimum Stock"
          },
          "name": {
            "anyOf": [
              {
                "maxLength": 200,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name"
          },
          "name_ar": {
            "maxLength": 200,
            "minLength": 1,
            "title": "Name Ar",
            "type": "string"
          },
          "purchase_unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Purchase Unit Id"
          },
          "sale_price": {
            "anyOf": [
              {
                "minimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sale Price"
          },
          "sale_unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sale Unit Id"
          },
          "sku": {
            "anyOf": [
              {
                "maxLength": 64,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sku"
          },
          "tracks_batches": {
            "default": false,
            "title": "Tracks Batches",
            "type": "boolean"
          }
        },
        "required": [
          "name_ar"
        ],
        "title": "ProductCreate",
        "type": "object"
      },
      "ProductDetailOut": {
        "properties": {
          "barcode": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Barcode"
          },
          "base_unit_code": {
            "title": "Base Unit Code",
            "type": "string"
          },
          "base_unit_id": {
            "format": "uuid",
            "title": "Base Unit Id",
            "type": "string"
          },
          "base_unit_name_ar": {
            "title": "Base Unit Name Ar",
            "type": "string"
          },
          "brand_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Brand Id"
          },
          "brand_name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Brand Name"
          },
          "category_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Category Id"
          },
          "category_name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Category Name"
          },
          "conversions": {
            "items": {
              "$ref": "#/components/schemas/ConversionOut"
            },
            "title": "Conversions",
            "type": "array"
          },
          "cost_price": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Cost Price"
          },
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "description": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Description"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "minimum_stock": {
            "title": "Minimum Stock",
            "type": "string"
          },
          "name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name"
          },
          "name_ar": {
            "title": "Name Ar",
            "type": "string"
          },
          "purchase_unit_code": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Purchase Unit Code"
          },
          "purchase_unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Purchase Unit Id"
          },
          "sale_price": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sale Price"
          },
          "sale_unit_code": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sale Unit Code"
          },
          "sale_unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sale Unit Id"
          },
          "sku": {
            "title": "Sku",
            "type": "string"
          },
          "status": {
            "$ref": "#/components/schemas/ProductStatus"
          },
          "stock_quantity": {
            "title": "Stock Quantity",
            "type": "string"
          },
          "stock_status": {
            "enum": [
              "out",
              "low",
              "ok"
            ],
            "title": "Stock Status",
            "type": "string"
          },
          "tracks_batches": {
            "title": "Tracks Batches",
            "type": "boolean"
          },
          "updated_at": {
            "format": "date-time",
            "title": "Updated At",
            "type": "string"
          }
        },
        "required": [
          "id",
          "sku",
          "barcode",
          "name_ar",
          "name",
          "description",
          "category_id",
          "category_name",
          "brand_id",
          "brand_name",
          "base_unit_id",
          "base_unit_code",
          "base_unit_name_ar",
          "purchase_unit_id",
          "purchase_unit_code",
          "sale_unit_id",
          "sale_unit_code",
          "cost_price",
          "sale_price",
          "minimum_stock",
          "tracks_batches",
          "status",
          "stock_quantity",
          "stock_status",
          "created_at",
          "updated_at",
          "conversions"
        ],
        "title": "ProductDetailOut",
        "type": "object"
      },
      "ProductListOut": {
        "properties": {
          "items": {
            "items": {
              "$ref": "#/components/schemas/ProductOut"
            },
            "title": "Items",
            "type": "array"
          },
          "page": {
            "title": "Page",
            "type": "integer"
          },
          "page_size": {
            "title": "Page Size",
            "type": "integer"
          },
          "total": {
            "title": "Total",
            "type": "integer"
          }
        },
        "required": [
          "items",
          "total",
          "page",
          "page_size"
        ],
        "title": "ProductListOut",
        "type": "object"
      },
      "ProductOut": {
        "properties": {
          "barcode": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Barcode"
          },
          "base_unit_code": {
            "title": "Base Unit Code",
            "type": "string"
          },
          "base_unit_id": {
            "format": "uuid",
            "title": "Base Unit Id",
            "type": "string"
          },
          "base_unit_name_ar": {
            "title": "Base Unit Name Ar",
            "type": "string"
          },
          "brand_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Brand Id"
          },
          "brand_name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Brand Name"
          },
          "category_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Category Id"
          },
          "category_name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Category Name"
          },
          "cost_price": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Cost Price"
          },
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "description": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Description"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "minimum_stock": {
            "title": "Minimum Stock",
            "type": "string"
          },
          "name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name"
          },
          "name_ar": {
            "title": "Name Ar",
            "type": "string"
          },
          "purchase_unit_code": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Purchase Unit Code"
          },
          "purchase_unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Purchase Unit Id"
          },
          "sale_price": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sale Price"
          },
          "sale_unit_code": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sale Unit Code"
          },
          "sale_unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sale Unit Id"
          },
          "sku": {
            "title": "Sku",
            "type": "string"
          },
          "status": {
            "$ref": "#/components/schemas/ProductStatus"
          },
          "stock_quantity": {
            "title": "Stock Quantity",
            "type": "string"
          },
          "stock_status": {
            "enum": [
              "out",
              "low",
              "ok"
            ],
            "title": "Stock Status",
            "type": "string"
          },
          "tracks_batches": {
            "title": "Tracks Batches",
            "type": "boolean"
          },
          "updated_at": {
            "format": "date-time",
            "title": "Updated At",
            "type": "string"
          }
        },
        "required": [
          "id",
          "sku",
          "barcode",
          "name_ar",
          "name",
          "description",
          "category_id",
          "category_name",
          "brand_id",
          "brand_name",
          "base_unit_id",
          "base_unit_code",
          "base_unit_name_ar",
          "purchase_unit_id",
          "purchase_unit_code",
          "sale_unit_id",
          "sale_unit_code",
          "cost_price",
          "sale_price",
          "minimum_stock",
          "tracks_batches",
          "status",
          "stock_quantity",
          "stock_status",
          "created_at",
          "updated_at"
        ],
        "title": "ProductOut",
        "type": "object"
      },
      "ProductStatus": {
        "enum": [
          "active",
          "archived"
        ],
        "title": "ProductStatus",
        "type": "string"
      },
      "ProductUpdate": {
        "properties": {
          "barcode": {
            "anyOf": [
              {
                "maxLength": 64,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Barcode"
          },
          "base_unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Base Unit Id"
          },
          "brand_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Brand Id"
          },
          "category_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Category Id"
          },
          "cost_price": {
            "anyOf": [
              {
                "minimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Cost Price"
          },
          "description": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Description"
          },
          "minimum_stock": {
            "anyOf": [
              {
                "minimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Minimum Stock"
          },
          "name": {
            "anyOf": [
              {
                "maxLength": 200,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name"
          },
          "name_ar": {
            "anyOf": [
              {
                "maxLength": 200,
                "minLength": 1,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name Ar"
          },
          "purchase_unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Purchase Unit Id"
          },
          "sale_price": {
            "anyOf": [
              {
                "minimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sale Price"
          },
          "sale_unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sale Unit Id"
          },
          "sku": {
            "anyOf": [
              {
                "maxLength": 64,
                "minLength": 1,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Sku"
          },
          "tracks_batches": {
            "anyOf": [
              {
                "type": "boolean"
              },
              {
                "type": "null"
              }
            ],
            "title": "Tracks Batches"
          }
        },
        "title": "ProductUpdate",
        "type": "object"
      },
      "PublicInvoiceOut": {
        "description": "What a customer sees from a link: no phone, no account balance.",
        "properties": {
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "discount": {
            "title": "Discount",
            "type": "string"
          },
          "lines": {
            "items": {
              "$ref": "#/components/schemas/PublicLineOut"
            },
            "title": "Lines",
            "type": "array"
          },
          "number": {
            "title": "Number",
            "type": "integer"
          },
          "paid": {
            "title": "Paid",
            "type": "string"
          },
          "remaining": {
            "title": "Remaining",
            "type": "string"
          },
          "returned_total": {
            "title": "Returned Total",
            "type": "string"
          },
          "shop_name": {
            "title": "Shop Name",
            "type": "string"
          },
          "subtotal": {
            "title": "Subtotal",
            "type": "string"
          },
          "total": {
            "title": "Total",
            "type": "string"
          }
        },
        "required": [
          "shop_name",
          "number",
          "created_at",
          "lines",
          "subtotal",
          "discount",
          "total",
          "paid",
          "remaining",
          "returned_total"
        ],
        "title": "PublicInvoiceOut",
        "type": "object"
      },
      "PublicLineOut": {
        "properties": {
          "line_total": {
            "title": "Line Total",
            "type": "string"
          },
          "name_ar": {
            "title": "Name Ar",
            "type": "string"
          },
          "quantity": {
            "title": "Quantity",
            "type": "string"
          },
          "unit_name_ar": {
            "title": "Unit Name Ar",
            "type": "string"
          },
          "unit_price": {
            "title": "Unit Price",
            "type": "string"
          }
        },
        "required": [
          "name_ar",
          "unit_name_ar",
          "quantity",
          "unit_price",
          "line_total"
        ],
        "title": "PublicLineOut",
        "type": "object"
      },
      "RefreshRequest": {
        "properties": {
          "tenant_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Tenant Id"
          }
        },
        "title": "RefreshRequest",
        "type": "object"
      },
      "RegisterRequest": {
        "properties": {
          "email": {
            "format": "email",
            "title": "Email",
            "type": "string"
          },
          "full_name": {
            "maxLength": 200,
            "minLength": 2,
            "title": "Full Name",
            "type": "string"
          },
          "password": {
            "maxLength": 128,
            "minLength": 10,
            "title": "Password",
            "type": "string"
          }
        },
        "required": [
          "email",
          "password",
          "full_name"
        ],
        "title": "RegisterRequest",
        "type": "object"
      },
      "ReturnIn": {
        "properties": {
          "idempotency_key": {
            "anyOf": [
              {
                "maxLength": 80,
                "minLength": 16,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Idempotency Key"
          },
          "lines": {
            "items": {
              "$ref": "#/components/schemas/ReturnLineIn"
            },
            "maxItems": 200,
            "minItems": 1,
            "title": "Lines",
            "type": "array"
          },
          "reason": {
            "maxLength": 300,
            "minLength": 3,
            "title": "Reason",
            "type": "string"
          }
        },
        "required": [
          "lines",
          "reason"
        ],
        "title": "ReturnIn",
        "type": "object"
      },
      "ReturnLineIn": {
        "properties": {
          "line_id": {
            "format": "uuid",
            "title": "Line Id",
            "type": "string"
          },
          "quantity": {
            "anyOf": [
              {
                "exclusiveMinimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              }
            ],
            "title": "Quantity"
          }
        },
        "required": [
          "line_id",
          "quantity"
        ],
        "title": "ReturnLineIn",
        "type": "object"
      },
      "ReturnOut": {
        "properties": {
          "cash_refund": {
            "title": "Cash Refund",
            "type": "string"
          },
          "credit_reduction": {
            "title": "Credit Reduction",
            "type": "string"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "number": {
            "title": "Number",
            "type": "integer"
          },
          "total": {
            "title": "Total",
            "type": "string"
          }
        },
        "required": [
          "id",
          "number",
          "total",
          "credit_reduction",
          "cash_refund"
        ],
        "title": "ReturnOut",
        "type": "object"
      },
      "ReviewItem": {
        "properties": {
          "base_unit_name_ar": {
            "title": "Base Unit Name Ar",
            "type": "string"
          },
          "batch_number": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Batch Number"
          },
          "counted_base_quantity": {
            "title": "Counted Base Quantity",
            "type": "string"
          },
          "current_quantity": {
            "title": "Current Quantity",
            "type": "string"
          },
          "difference": {
            "title": "Difference",
            "type": "string"
          },
          "line_id": {
            "format": "uuid",
            "title": "Line Id",
            "type": "string"
          },
          "name_ar": {
            "title": "Name Ar",
            "type": "string"
          },
          "product_id": {
            "format": "uuid",
            "title": "Product Id",
            "type": "string"
          },
          "shortage_reason": {
            "$ref": "#/components/schemas/ShortageReason"
          },
          "system_quantity_at_count": {
            "title": "System Quantity At Count",
            "type": "string"
          }
        },
        "required": [
          "line_id",
          "product_id",
          "name_ar",
          "batch_number",
          "base_unit_name_ar",
          "system_quantity_at_count",
          "counted_base_quantity",
          "difference",
          "current_quantity",
          "shortage_reason"
        ],
        "title": "ReviewItem",
        "type": "object"
      },
      "ReviewOut": {
        "properties": {
          "shortages": {
            "items": {
              "$ref": "#/components/schemas/ReviewItem"
            },
            "title": "Shortages",
            "type": "array"
          },
          "surpluses": {
            "items": {
              "$ref": "#/components/schemas/ReviewItem"
            },
            "title": "Surpluses",
            "type": "array"
          },
          "unchanged": {
            "title": "Unchanged",
            "type": "integer"
          },
          "uncounted": {
            "items": {
              "$ref": "#/components/schemas/UncountedItem"
            },
            "title": "Uncounted",
            "type": "array"
          }
        },
        "required": [
          "shortages",
          "surpluses",
          "unchanged",
          "uncounted"
        ],
        "title": "ReviewOut",
        "type": "object"
      },
      "SaleIn": {
        "properties": {
          "customer_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Customer Id"
          },
          "discount": {
            "anyOf": [
              {
                "minimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              }
            ],
            "default": "0",
            "title": "Discount"
          },
          "idempotency_key": {
            "maxLength": 80,
            "minLength": 16,
            "title": "Idempotency Key",
            "type": "string"
          },
          "lines": {
            "items": {
              "$ref": "#/components/schemas/SaleLineIn"
            },
            "maxItems": 200,
            "minItems": 1,
            "title": "Lines",
            "type": "array"
          },
          "paid": {
            "anyOf": [
              {
                "minimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Paid"
          }
        },
        "required": [
          "lines",
          "idempotency_key"
        ],
        "title": "SaleIn",
        "type": "object"
      },
      "SaleLineIn": {
        "properties": {
          "product_id": {
            "format": "uuid",
            "title": "Product Id",
            "type": "string"
          },
          "quantity": {
            "anyOf": [
              {
                "exclusiveMinimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              }
            ],
            "title": "Quantity"
          },
          "unit_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Unit Id"
          },
          "unit_price": {
            "anyOf": [
              {
                "minimum": 0.0,
                "type": "number"
              },
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Unit Price"
          }
        },
        "required": [
          "product_id",
          "quantity"
        ],
        "title": "SaleLineIn",
        "type": "object"
      },
      "SaleLineOut": {
        "properties": {
          "base_quantity": {
            "title": "Base Quantity",
            "type": "string"
          },
          "batches": {
            "items": {
              "$ref": "#/components/schemas/BatchDrawOut"
            },
            "title": "Batches",
            "type": "array"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "line_total": {
            "title": "Line Total",
            "type": "string"
          },
          "name_ar": {
            "title": "Name Ar",
            "type": "string"
          },
          "product_id": {
            "format": "uuid",
            "title": "Product Id",
            "type": "string"
          },
          "quantity": {
            "title": "Quantity",
            "type": "string"
          },
          "returned_quantity": {
            "title": "Returned Quantity",
            "type": "string"
          },
          "unit_id": {
            "format": "uuid",
            "title": "Unit Id",
            "type": "string"
          },
          "unit_name_ar": {
            "title": "Unit Name Ar",
            "type": "string"
          },
          "unit_price": {
            "title": "Unit Price",
            "type": "string"
          }
        },
        "required": [
          "id",
          "product_id",
          "name_ar",
          "unit_id",
          "unit_name_ar",
          "quantity",
          "base_quantity",
          "unit_price",
          "line_total",
          "returned_quantity",
          "batches"
        ],
        "title": "SaleLineOut",
        "type": "object"
      },
      "SaleListOut": {
        "properties": {
          "items": {
            "items": {
              "$ref": "#/components/schemas/SaleSummaryOut"
            },
            "title": "Items",
            "type": "array"
          },
          "page": {
            "title": "Page",
            "type": "integer"
          },
          "page_size": {
            "title": "Page Size",
            "type": "integer"
          },
          "total": {
            "title": "Total",
            "type": "integer"
          }
        },
        "required": [
          "items",
          "total",
          "page",
          "page_size"
        ],
        "title": "SaleListOut",
        "type": "object"
      },
      "SaleOut": {
        "properties": {
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "created_by_name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Created By Name"
          },
          "credit": {
            "title": "Credit",
            "type": "string"
          },
          "customer": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/CustomerRef"
              },
              {
                "type": "null"
              }
            ]
          },
          "discount": {
            "title": "Discount",
            "type": "string"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "lines": {
            "items": {
              "$ref": "#/components/schemas/SaleLineOut"
            },
            "title": "Lines",
            "type": "array"
          },
          "number": {
            "title": "Number",
            "type": "integer"
          },
          "paid": {
            "title": "Paid",
            "type": "string"
          },
          "returned_total": {
            "title": "Returned Total",
            "type": "string"
          },
          "shared": {
            "title": "Shared",
            "type": "boolean"
          },
          "subtotal": {
            "title": "Subtotal",
            "type": "string"
          },
          "total": {
            "title": "Total",
            "type": "string"
          }
        },
        "required": [
          "id",
          "number",
          "customer",
          "lines",
          "subtotal",
          "discount",
          "total",
          "paid",
          "credit",
          "returned_total",
          "created_at",
          "created_by_name",
          "shared"
        ],
        "title": "SaleOut",
        "type": "object"
      },
      "SaleSummaryOut": {
        "properties": {
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "created_by_name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Created By Name"
          },
          "credit": {
            "title": "Credit",
            "type": "string"
          },
          "customer_name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Customer Name"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "number": {
            "title": "Number",
            "type": "integer"
          },
          "total": {
            "title": "Total",
            "type": "string"
          }
        },
        "required": [
          "id",
          "number",
          "customer_name",
          "total",
          "credit",
          "created_at",
          "created_by_name"
        ],
        "title": "SaleSummaryOut",
        "type": "object"
      },
      "SessionOut": {
        "properties": {
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "expires_at": {
            "format": "date-time",
            "title": "Expires At",
            "type": "string"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "is_current": {
            "title": "Is Current",
            "type": "boolean"
          },
          "user_agent": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "User Agent"
          }
        },
        "required": [
          "id",
          "created_at",
          "expires_at",
          "user_agent",
          "is_current"
        ],
        "title": "SessionOut",
        "type": "object"
      },
      "ShareOut": {
        "properties": {
          "url": {
            "title": "Url",
            "type": "string"
          }
        },
        "required": [
          "url"
        ],
        "title": "ShareOut",
        "type": "object"
      },
      "ShortageReason": {
        "enum": [
          "shortage",
          "damage",
          "expiry"
        ],
        "title": "ShortageReason",
        "type": "string"
      },
      "SourceOut": {
        "properties": {
          "label": {
            "title": "Label",
            "type": "string"
          },
          "tool": {
            "title": "Tool",
            "type": "string"
          }
        },
        "required": [
          "tool",
          "label"
        ],
        "title": "SourceOut",
        "type": "object"
      },
      "StatementLineOut": {
        "properties": {
          "amount": {
            "title": "Amount",
            "type": "string"
          },
          "balance_after": {
            "title": "Balance After",
            "type": "string"
          },
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "created_by_name": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Created By Name"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "kind": {
            "$ref": "#/components/schemas/LedgerKind"
          },
          "note": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Note"
          },
          "reference_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Reference Id"
          },
          "reference_type": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Reference Type"
          }
        },
        "required": [
          "id",
          "kind",
          "amount",
          "balance_after",
          "reference_type",
          "reference_id",
          "note",
          "created_at",
          "created_by_name"
        ],
        "title": "StatementLineOut",
        "type": "object"
      },
      "StatementOut": {
        "properties": {
          "balance": {
            "title": "Balance",
            "type": "string"
          },
          "customer": {
            "$ref": "#/components/schemas/CustomerOut"
          },
          "lines": {
            "items": {
              "$ref": "#/components/schemas/StatementLineOut"
            },
            "title": "Lines",
            "type": "array"
          }
        },
        "required": [
          "customer",
          "lines",
          "balance"
        ],
        "title": "StatementOut",
        "type": "object"
      },
      "StatusOut": {
        "properties": {
          "enabled": {
            "title": "Enabled",
            "type": "boolean"
          },
          "remaining_today": {
            "title": "Remaining Today",
            "type": "integer"
          }
        },
        "required": [
          "enabled",
          "remaining_today"
        ],
        "title": "StatusOut",
        "type": "object"
      },
      "StockMovementType": {
        "description": "Canonical movement vocabulary.\n\nEvery value is defined now so the ledger never needs a destructive enum\nmigration; only the ones in ``IMPLEMENTED_MOVEMENT_TYPES`` are writable in\nSprint 03. Sale/purchase/transfer workflows arrive with their modules.",
        "enum": [
          "opening_balance",
          "purchase",
          "sale",
          "customer_return",
          "supplier_return",
          "adjustment_in",
          "adjustment_out",
          "damage",
          "expiry",
          "transfer_in",
          "transfer_out"
        ],
        "title": "StockMovementType",
        "type": "string"
      },
      "StocktakeCreate": {
        "properties": {
          "blind": {
            "default": true,
            "title": "Blind",
            "type": "boolean"
          },
          "category_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Category Id"
          },
          "name": {
            "anyOf": [
              {
                "maxLength": 120,
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Name"
          },
          "scope": {
            "$ref": "#/components/schemas/StocktakeScope",
            "default": "all"
          }
        },
        "title": "StocktakeCreate",
        "type": "object"
      },
      "StocktakeListOut": {
        "properties": {
          "items": {
            "items": {
              "$ref": "#/components/schemas/StocktakeOut"
            },
            "title": "Items",
            "type": "array"
          }
        },
        "required": [
          "items"
        ],
        "title": "StocktakeListOut",
        "type": "object"
      },
      "StocktakeOut": {
        "properties": {
          "applied_at": {
            "anyOf": [
              {
                "format": "date-time",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Applied At"
          },
          "blind": {
            "title": "Blind",
            "type": "boolean"
          },
          "category_id": {
            "anyOf": [
              {
                "format": "uuid",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Category Id"
          },
          "counted_lines": {
            "title": "Counted Lines",
            "type": "integer"
          },
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "name": {
            "title": "Name",
            "type": "string"
          },
          "scope": {
            "$ref": "#/components/schemas/StocktakeScope"
          },
          "status": {
            "$ref": "#/components/schemas/StocktakeStatus"
          },
          "total_lines": {
            "title": "Total Lines",
            "type": "integer"
          }
        },
        "required": [
          "id",
          "name",
          "scope",
          "category_id",
          "blind",
          "status",
          "created_at",
          "applied_at",
          "total_lines",
          "counted_lines"
        ],
        "title": "StocktakeOut",
        "type": "object"
      },
      "StocktakeScope": {
        "enum": [
          "all",
          "category"
        ],
        "title": "StocktakeScope",
        "type": "string"
      },
      "StocktakeStatus": {
        "enum": [
          "open",
          "applied",
          "cancelled"
        ],
        "title": "StocktakeStatus",
        "type": "string"
      },
      "TenantMemberOut": {
        "description": "A colleague inside the current tenant. Never exposes hashes.",
        "properties": {
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "email": {
            "format": "email",
            "title": "Email",
            "type": "string"
          },
          "full_name": {
            "title": "Full Name",
            "type": "string"
          },
          "is_active": {
            "title": "Is Active",
            "type": "boolean"
          },
          "membership_id": {
            "format": "uuid",
            "title": "Membership Id",
            "type": "string"
          },
          "role": {
            "$ref": "#/components/schemas/MembershipRole"
          },
          "status": {
            "$ref": "#/components/schemas/MembershipStatus"
          },
          "user_id": {
            "format": "uuid",
            "title": "User Id",
            "type": "string"
          }
        },
        "required": [
          "membership_id",
          "user_id",
          "email",
          "full_name",
          "role",
          "status",
          "is_active",
          "created_at"
        ],
        "title": "TenantMemberOut",
        "type": "object"
      },
      "TenantMembershipOut": {
        "description": "A tenant the current user can enter, with the role inside it.",
        "properties": {
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "membership_status": {
            "$ref": "#/components/schemas/MembershipStatus"
          },
          "name": {
            "title": "Name",
            "type": "string"
          },
          "role": {
            "$ref": "#/components/schemas/MembershipRole"
          },
          "slug": {
            "title": "Slug",
            "type": "string"
          },
          "status": {
            "$ref": "#/components/schemas/TenantStatus"
          }
        },
        "required": [
          "id",
          "name",
          "slug",
          "status",
          "role",
          "membership_status"
        ],
        "title": "TenantMembershipOut",
        "type": "object"
      },
      "TenantOut": {
        "properties": {
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "name": {
            "title": "Name",
            "type": "string"
          },
          "slug": {
            "title": "Slug",
            "type": "string"
          },
          "status": {
            "$ref": "#/components/schemas/TenantStatus"
          }
        },
        "required": [
          "id",
          "name",
          "slug",
          "status",
          "created_at"
        ],
        "title": "TenantOut",
        "type": "object"
      },
      "TenantStatus": {
        "enum": [
          "active",
          "suspended"
        ],
        "title": "TenantStatus",
        "type": "string"
      },
      "TokenResponse": {
        "properties": {
          "access_token": {
            "title": "Access Token",
            "type": "string"
          },
          "expires_in": {
            "title": "Expires In",
            "type": "integer"
          },
          "permissions": {
            "default": [],
            "items": {
              "$ref": "#/components/schemas/Permission"
            },
            "title": "Permissions",
            "type": "array"
          },
          "requires_tenant_selection": {
            "default": false,
            "title": "Requires Tenant Selection",
            "type": "boolean"
          },
          "role": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/MembershipRole"
              },
              {
                "type": "null"
              }
            ]
          },
          "tenant": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/TenantOut"
              },
              {
                "type": "null"
              }
            ]
          },
          "tenants": {
            "default": [],
            "items": {
              "$ref": "#/components/schemas/TenantMembershipOut"
            },
            "title": "Tenants",
            "type": "array"
          },
          "token_type": {
            "default": "bearer",
            "title": "Token Type",
            "type": "string"
          },
          "user": {
            "$ref": "#/components/schemas/UserOut"
          }
        },
        "required": [
          "access_token",
          "expires_in",
          "user"
        ],
        "title": "TokenResponse",
        "type": "object"
      },
      "TurnIn": {
        "properties": {
          "content": {
            "maxLength": 4000,
            "minLength": 1,
            "title": "Content",
            "type": "string"
          },
          "role": {
            "enum": [
              "user",
              "assistant"
            ],
            "title": "Role",
            "type": "string"
          }
        },
        "required": [
          "role",
          "content"
        ],
        "title": "TurnIn",
        "type": "object"
      },
      "UncountedItem": {
        "properties": {
          "batch_number": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Batch Number"
          },
          "line_id": {
            "format": "uuid",
            "title": "Line Id",
            "type": "string"
          },
          "name_ar": {
            "title": "Name Ar",
            "type": "string"
          },
          "product_id": {
            "format": "uuid",
            "title": "Product Id",
            "type": "string"
          }
        },
        "required": [
          "line_id",
          "product_id",
          "name_ar",
          "batch_number"
        ],
        "title": "UncountedItem",
        "type": "object"
      },
      "UnitDimension": {
        "description": "Physical dimension. Conversions are only allowed within a dimension.",
        "enum": [
          "count",
          "mass",
          "volume"
        ],
        "title": "UnitDimension",
        "type": "string"
      },
      "UnitOut": {
        "properties": {
          "code": {
            "title": "Code",
            "type": "string"
          },
          "dimension": {
            "$ref": "#/components/schemas/UnitDimension"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "name": {
            "title": "Name",
            "type": "string"
          },
          "name_ar": {
            "title": "Name Ar",
            "type": "string"
          }
        },
        "required": [
          "id",
          "code",
          "name",
          "name_ar",
          "dimension"
        ],
        "title": "UnitOut",
        "type": "object"
      },
      "UpdateTenantRequest": {
        "properties": {
          "name": {
            "maxLength": 200,
            "minLength": 2,
            "title": "Name",
            "type": "string"
          }
        },
        "required": [
          "name"
        ],
        "title": "UpdateTenantRequest",
        "type": "object"
      },
      "UserOut": {
        "properties": {
          "created_at": {
            "format": "date-time",
            "title": "Created At",
            "type": "string"
          },
          "email": {
            "format": "email",
            "title": "Email",
            "type": "string"
          },
          "email_verified_at": {
            "anyOf": [
              {
                "format": "date-time",
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Email Verified At"
          },
          "full_name": {
            "title": "Full Name",
            "type": "string"
          },
          "id": {
            "format": "uuid",
            "title": "Id",
            "type": "string"
          },
          "is_active": {
            "title": "Is Active",
            "type": "boolean"
          }
        },
        "required": [
          "id",
          "email",
          "full_name",
          "is_active",
          "email_verified_at",
          "created_at"
        ],
        "title": "UserOut",
        "type": "object"
      },
      "ValidationError": {
        "properties": {
          "ctx": {
            "title": "Context",
            "type": "object"
          },
          "input": {
            "title": "Input"
          },
          "loc": {
            "items": {
              "anyOf": [
                {
                  "type": "string"
                },
                {
                  "type": "integer"
                }
              ]
            },
            "title": "Location",
            "type": "array"
          },
          "msg": {
            "title": "Message",
            "type": "string"
          },
          "type": {
            "title": "Error Type",
            "type": "string"
          }
        },
        "required": [
          "loc",
          "msg",
          "type"
        ],
        "title": "ValidationError",
        "type": "object"
      }
    },
    "securitySchemes": {
      "HTTPBearer": {
        "scheme": "bearer",
        "type": "http"
      }
    }
  },
  "info": {
    "title": "ZAIN AGRI API",
    "version": "0.1.0"
  },
  "openapi": "3.1.0",
  "paths": {
    "/api/v1/assistant/chat": {
      "post": {
        "operationId": "chat_api_v1_assistant_chat_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/ChatIn"
              }
            }
          },
          "required": true
        },
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ChatOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Chat",
        "tags": [
          "assistant"
        ]
      }
    },
    "/api/v1/assistant/status": {
      "get": {
        "operationId": "assistant_status_api_v1_assistant_status_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/StatusOut"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Assistant Status",
        "tags": [
          "assistant"
        ]
      }
    },
    "/api/v1/audit": {
      "get": {
        "operationId": "list_audit_logs_api_v1_audit_get",
        "parameters": [
          {
            "in": "query",
            "name": "page",
            "required": false,
            "schema": {
              "default": 1,
              "minimum": 1,
              "title": "Page",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "page_size",
            "required": false,
            "schema": {
              "default": 25,
              "maximum": 100,
              "minimum": 1,
              "title": "Page Size",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "entity_type",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "maxLength": 60,
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Entity Type"
            }
          },
          {
            "in": "query",
            "name": "entity_id",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "format": "uuid",
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Entity Id"
            }
          },
          {
            "in": "query",
            "name": "action",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "maxLength": 80,
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Action"
            }
          },
          {
            "in": "query",
            "name": "actor_id",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "format": "uuid",
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Actor Id"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/AuditListOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Audit Logs",
        "tags": [
          "audit"
        ]
      }
    },
    "/api/v1/auth/login": {
      "post": {
        "operationId": "login_api_v1_auth_login_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/LoginRequest"
              }
            }
          },
          "required": true
        },
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/TokenResponse"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "summary": "Login",
        "tags": [
          "auth"
        ]
      }
    },
    "/api/v1/auth/logout": {
      "post": {
        "operationId": "logout_api_v1_auth_logout_post",
        "responses": {
          "204": {
            "description": "Successful Response"
          }
        },
        "summary": "Logout",
        "tags": [
          "auth"
        ]
      }
    },
    "/api/v1/auth/logout-all": {
      "post": {
        "operationId": "logout_all_api_v1_auth_logout_all_post",
        "responses": {
          "204": {
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Logout All",
        "tags": [
          "auth"
        ]
      }
    },
    "/api/v1/auth/me": {
      "get": {
        "description": "Current identity, the workspace bound to this session, and the choices.\n\nA workspace that was revoked, suspended or deleted since the token was\nminted is simply not reported as current — the client is sent back to\ntenant selection instead of being half-authorised.",
        "operationId": "me_api_v1_auth_me_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/MeResponse"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Me",
        "tags": [
          "auth"
        ]
      }
    },
    "/api/v1/auth/password-reset/confirm": {
      "post": {
        "operationId": "confirm_password_reset_api_v1_auth_password_reset_confirm_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/PasswordResetConfirm"
              }
            }
          },
          "required": true
        },
        "responses": {
          "204": {
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "summary": "Confirm Password Reset",
        "tags": [
          "auth"
        ]
      }
    },
    "/api/v1/auth/password-reset/request": {
      "post": {
        "description": "Always 202 with the same body: never reveals whether the account exists.",
        "operationId": "request_password_reset_api_v1_auth_password_reset_request_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/PasswordResetRequest"
              }
            }
          },
          "required": true
        },
        "responses": {
          "202": {
            "content": {
              "application/json": {
                "schema": {
                  "additionalProperties": {
                    "type": "string"
                  },
                  "title": "Response Request Password Reset Api V1 Auth Password Reset Request Post",
                  "type": "object"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "summary": "Request Password Reset",
        "tags": [
          "auth"
        ]
      }
    },
    "/api/v1/auth/refresh": {
      "post": {
        "operationId": "refresh_api_v1_auth_refresh_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/RefreshRequest"
              }
            }
          },
          "required": true
        },
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/TokenResponse"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "summary": "Refresh",
        "tags": [
          "auth"
        ]
      }
    },
    "/api/v1/auth/register": {
      "post": {
        "operationId": "register_api_v1_auth_register_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/RegisterRequest"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/TokenResponse"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "summary": "Register",
        "tags": [
          "auth"
        ]
      }
    },
    "/api/v1/auth/sessions": {
      "get": {
        "operationId": "list_sessions_api_v1_auth_sessions_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "items": {
                    "$ref": "#/components/schemas/SessionOut"
                  },
                  "title": "Response List Sessions Api V1 Auth Sessions Get",
                  "type": "array"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Sessions",
        "tags": [
          "auth"
        ]
      }
    },
    "/api/v1/auth/sessions/{session_id}": {
      "delete": {
        "operationId": "revoke_session_api_v1_auth_sessions__session_id__delete",
        "parameters": [
          {
            "in": "path",
            "name": "session_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Session Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "204": {
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Revoke Session",
        "tags": [
          "auth"
        ]
      }
    },
    "/api/v1/backup/confirm": {
      "post": {
        "description": "Opened from the emailed link; works without signing in.",
        "operationId": "confirm_backup_address_api_v1_backup_confirm_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/ConfirmIn"
              }
            }
          },
          "required": true
        },
        "responses": {
          "204": {
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "summary": "Confirm Backup Address",
        "tags": [
          "backup"
        ]
      }
    },
    "/api/v1/brands": {
      "get": {
        "operationId": "list_brands_api_v1_brands_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "items": {
                    "$ref": "#/components/schemas/BrandOut"
                  },
                  "title": "Response List Brands Api V1 Brands Get",
                  "type": "array"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Brands",
        "tags": [
          "catalog"
        ]
      },
      "post": {
        "operationId": "create_brand_api_v1_brands_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/BrandCreate"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/BrandOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Create Brand",
        "tags": [
          "catalog"
        ]
      }
    },
    "/api/v1/categories": {
      "get": {
        "operationId": "list_categories_api_v1_categories_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "items": {
                    "$ref": "#/components/schemas/CategoryOut"
                  },
                  "title": "Response List Categories Api V1 Categories Get",
                  "type": "array"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Categories",
        "tags": [
          "catalog"
        ]
      },
      "post": {
        "operationId": "create_category_api_v1_categories_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/CategoryCreate"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/CategoryOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Create Category",
        "tags": [
          "catalog"
        ]
      }
    },
    "/api/v1/categories/{category_id}": {
      "patch": {
        "operationId": "update_category_api_v1_categories__category_id__patch",
        "parameters": [
          {
            "in": "path",
            "name": "category_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Category Id",
              "type": "string"
            }
          }
        ],
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/CategoryUpdate"
              }
            }
          },
          "required": true
        },
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/CategoryOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Update Category",
        "tags": [
          "catalog"
        ]
      }
    },
    "/api/v1/customers": {
      "get": {
        "operationId": "list_customers_api_v1_customers_get",
        "parameters": [
          {
            "in": "query",
            "name": "q",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "maxLength": 100,
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Q"
            }
          },
          {
            "in": "query",
            "name": "owes",
            "required": false,
            "schema": {
              "default": false,
              "title": "Owes",
              "type": "boolean"
            }
          },
          {
            "in": "query",
            "name": "include_inactive",
            "required": false,
            "schema": {
              "default": false,
              "title": "Include Inactive",
              "type": "boolean"
            }
          },
          {
            "in": "query",
            "name": "page",
            "required": false,
            "schema": {
              "default": 1,
              "minimum": 1,
              "title": "Page",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "page_size",
            "required": false,
            "schema": {
              "default": 50,
              "maximum": 100,
              "minimum": 1,
              "title": "Page Size",
              "type": "integer"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/CustomerListOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Customers",
        "tags": [
          "customers"
        ]
      },
      "post": {
        "operationId": "create_customer_api_v1_customers_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/CustomerCreate"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/CustomerOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Create Customer",
        "tags": [
          "customers"
        ]
      }
    },
    "/api/v1/customers/{customer_id}": {
      "patch": {
        "operationId": "update_customer_api_v1_customers__customer_id__patch",
        "parameters": [
          {
            "in": "path",
            "name": "customer_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Customer Id",
              "type": "string"
            }
          }
        ],
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/CustomerUpdate"
              }
            }
          },
          "required": true
        },
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/CustomerOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Update Customer",
        "tags": [
          "customers"
        ]
      }
    },
    "/api/v1/customers/{customer_id}/corrections": {
      "post": {
        "operationId": "record_correction_api_v1_customers__customer_id__corrections_post",
        "parameters": [
          {
            "in": "path",
            "name": "customer_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Customer Id",
              "type": "string"
            }
          }
        ],
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/CorrectionIn"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/CustomerOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Record Correction",
        "tags": [
          "customers"
        ]
      }
    },
    "/api/v1/customers/{customer_id}/payments": {
      "post": {
        "operationId": "record_payment_api_v1_customers__customer_id__payments_post",
        "parameters": [
          {
            "in": "path",
            "name": "customer_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Customer Id",
              "type": "string"
            }
          }
        ],
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/PaymentIn"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/CustomerOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Record Payment",
        "tags": [
          "customers"
        ]
      }
    },
    "/api/v1/customers/{customer_id}/statement": {
      "get": {
        "operationId": "customer_statement_api_v1_customers__customer_id__statement_get",
        "parameters": [
          {
            "in": "path",
            "name": "customer_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Customer Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/StatementOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Customer Statement",
        "tags": [
          "customers"
        ]
      }
    },
    "/api/v1/imports/analyze": {
      "post": {
        "operationId": "analyze_api_v1_imports_analyze_post",
        "parameters": [
          {
            "in": "query",
            "name": "filename",
            "required": true,
            "schema": {
              "maxLength": 255,
              "minLength": 1,
              "title": "Filename",
              "type": "string"
            }
          },
          {
            "in": "query",
            "name": "sheet",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "maxLength": 120,
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Sheet"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/AnalyzeOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Analyze",
        "tags": [
          "import"
        ]
      }
    },
    "/api/v1/imports/commit": {
      "post": {
        "operationId": "commit_api_v1_imports_commit_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/ImportRequest"
              }
            }
          },
          "required": true
        },
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/CommitOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Commit",
        "tags": [
          "import"
        ]
      }
    },
    "/api/v1/imports/preview": {
      "post": {
        "operationId": "preview_api_v1_imports_preview_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/ImportRequest"
              }
            }
          },
          "required": true
        },
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/PreviewOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Preview",
        "tags": [
          "import"
        ]
      }
    },
    "/api/v1/imports/template": {
      "get": {
        "operationId": "template_api_v1_imports_template_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {}
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Template",
        "tags": [
          "import"
        ]
      }
    },
    "/api/v1/inventory": {
      "get": {
        "operationId": "list_inventory_api_v1_inventory_get",
        "parameters": [
          {
            "in": "query",
            "name": "page",
            "required": false,
            "schema": {
              "default": 1,
              "minimum": 1,
              "title": "Page",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "page_size",
            "required": false,
            "schema": {
              "default": 25,
              "maximum": 100,
              "minimum": 1,
              "title": "Page Size",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "q",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "maxLength": 100,
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Q"
            }
          },
          {
            "in": "query",
            "name": "category_id",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "format": "uuid",
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Category Id"
            }
          },
          {
            "in": "query",
            "name": "stock",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "enum": [
                    "out",
                    "low",
                    "ok"
                  ],
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Stock"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/InventoryListOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Inventory",
        "tags": [
          "inventory"
        ]
      }
    },
    "/api/v1/inventory/adjustments": {
      "post": {
        "operationId": "create_adjustment_api_v1_inventory_adjustments_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/AdjustmentRequest"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/AdjustmentOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Create Adjustment",
        "tags": [
          "inventory"
        ]
      }
    },
    "/api/v1/inventory/batches": {
      "get": {
        "operationId": "list_batches_api_v1_inventory_batches_get",
        "parameters": [
          {
            "in": "query",
            "name": "page",
            "required": false,
            "schema": {
              "default": 1,
              "minimum": 1,
              "title": "Page",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "page_size",
            "required": false,
            "schema": {
              "default": 25,
              "maximum": 100,
              "minimum": 1,
              "title": "Page Size",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "product_id",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "format": "uuid",
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Product Id"
            }
          },
          {
            "in": "query",
            "name": "q",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "maxLength": 80,
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Q"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/BatchListOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Batches",
        "tags": [
          "inventory"
        ]
      },
      "post": {
        "operationId": "create_batch_api_v1_inventory_batches_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/BatchCreate"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/BatchOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Create Batch",
        "tags": [
          "inventory"
        ]
      }
    },
    "/api/v1/inventory/movements": {
      "get": {
        "operationId": "list_movements_api_v1_inventory_movements_get",
        "parameters": [
          {
            "in": "query",
            "name": "page",
            "required": false,
            "schema": {
              "default": 1,
              "minimum": 1,
              "title": "Page",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "page_size",
            "required": false,
            "schema": {
              "default": 25,
              "maximum": 100,
              "minimum": 1,
              "title": "Page Size",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "product_id",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "format": "uuid",
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Product Id"
            }
          },
          {
            "in": "query",
            "name": "movement_type",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "$ref": "#/components/schemas/StockMovementType"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Movement Type"
            }
          },
          {
            "in": "query",
            "name": "batch_id",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "format": "uuid",
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Batch Id"
            }
          },
          {
            "in": "query",
            "name": "created_from",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "format": "date-time",
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Created From"
            }
          },
          {
            "in": "query",
            "name": "created_to",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "format": "date-time",
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Created To"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/MovementListOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Movements",
        "tags": [
          "inventory"
        ]
      }
    },
    "/api/v1/inventory/{product_id}": {
      "get": {
        "operationId": "get_inventory_detail_api_v1_inventory__product_id__get",
        "parameters": [
          {
            "in": "path",
            "name": "product_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Product Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/InventoryDetailOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Get Inventory Detail",
        "tags": [
          "inventory"
        ]
      }
    },
    "/api/v1/products": {
      "get": {
        "operationId": "list_products_api_v1_products_get",
        "parameters": [
          {
            "in": "query",
            "name": "page",
            "required": false,
            "schema": {
              "default": 1,
              "minimum": 1,
              "title": "Page",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "page_size",
            "required": false,
            "schema": {
              "default": 25,
              "maximum": 100,
              "minimum": 1,
              "title": "Page Size",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "q",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "maxLength": 100,
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Q"
            }
          },
          {
            "in": "query",
            "name": "category_id",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "format": "uuid",
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Category Id"
            }
          },
          {
            "in": "query",
            "name": "status",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "$ref": "#/components/schemas/ProductStatus"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Status"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ProductListOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Products",
        "tags": [
          "catalog"
        ]
      },
      "post": {
        "operationId": "create_product_api_v1_products_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/ProductCreate"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ProductDetailOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Create Product",
        "tags": [
          "catalog"
        ]
      }
    },
    "/api/v1/products/{product_id}": {
      "delete": {
        "description": "Archive, never delete: movements must keep pointing at the product.",
        "operationId": "archive_product_api_v1_products__product_id__delete",
        "parameters": [
          {
            "in": "path",
            "name": "product_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Product Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ProductDetailOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Archive Product",
        "tags": [
          "catalog"
        ]
      },
      "get": {
        "operationId": "get_product_api_v1_products__product_id__get",
        "parameters": [
          {
            "in": "path",
            "name": "product_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Product Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ProductDetailOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Get Product",
        "tags": [
          "catalog"
        ]
      },
      "patch": {
        "operationId": "update_product_api_v1_products__product_id__patch",
        "parameters": [
          {
            "in": "path",
            "name": "product_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Product Id",
              "type": "string"
            }
          }
        ],
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/ProductUpdate"
              }
            }
          },
          "required": true
        },
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ProductDetailOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Update Product",
        "tags": [
          "catalog"
        ]
      }
    },
    "/api/v1/products/{product_id}/conversions": {
      "post": {
        "operationId": "create_conversion_api_v1_products__product_id__conversions_post",
        "parameters": [
          {
            "in": "path",
            "name": "product_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Product Id",
              "type": "string"
            }
          }
        ],
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/ConversionCreate"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ConversionOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Create Conversion",
        "tags": [
          "catalog"
        ]
      }
    },
    "/api/v1/products/{product_id}/restore": {
      "post": {
        "operationId": "restore_product_api_v1_products__product_id__restore_post",
        "parameters": [
          {
            "in": "path",
            "name": "product_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Product Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ProductDetailOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Restore Product",
        "tags": [
          "catalog"
        ]
      }
    },
    "/api/v1/public/invoices/{token}": {
      "get": {
        "operationId": "public_invoice_api_v1_public_invoices__token__get",
        "parameters": [
          {
            "in": "path",
            "name": "token",
            "required": true,
            "schema": {
              "maxLength": 100,
              "minLength": 16,
              "title": "Token",
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/PublicInvoiceOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "summary": "Public Invoice",
        "tags": [
          "public"
        ]
      }
    },
    "/api/v1/sales": {
      "get": {
        "operationId": "list_sales_api_v1_sales_get",
        "parameters": [
          {
            "in": "query",
            "name": "q",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "maxLength": 100,
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Q"
            }
          },
          {
            "in": "query",
            "name": "customer_id",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "format": "uuid",
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Customer Id"
            }
          },
          {
            "in": "query",
            "name": "page",
            "required": false,
            "schema": {
              "default": 1,
              "minimum": 1,
              "title": "Page",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "page_size",
            "required": false,
            "schema": {
              "default": 25,
              "maximum": 100,
              "minimum": 1,
              "title": "Page Size",
              "type": "integer"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/SaleListOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Sales",
        "tags": [
          "sales"
        ]
      },
      "post": {
        "operationId": "create_sale_api_v1_sales_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/SaleIn"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/SaleOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Create Sale",
        "tags": [
          "sales"
        ]
      }
    },
    "/api/v1/sales/{invoice_id}": {
      "get": {
        "operationId": "get_sale_api_v1_sales__invoice_id__get",
        "parameters": [
          {
            "in": "path",
            "name": "invoice_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Invoice Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/SaleOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Get Sale",
        "tags": [
          "sales"
        ]
      }
    },
    "/api/v1/sales/{invoice_id}/returns": {
      "post": {
        "operationId": "create_return_api_v1_sales__invoice_id__returns_post",
        "parameters": [
          {
            "in": "path",
            "name": "invoice_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Invoice Id",
              "type": "string"
            }
          }
        ],
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/ReturnIn"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ReturnOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Create Return",
        "tags": [
          "sales"
        ]
      }
    },
    "/api/v1/sales/{invoice_id}/share": {
      "delete": {
        "operationId": "revoke_invoice_link_api_v1_sales__invoice_id__share_delete",
        "parameters": [
          {
            "in": "path",
            "name": "invoice_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Invoice Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "204": {
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Revoke Invoice Link",
        "tags": [
          "sales"
        ]
      },
      "post": {
        "operationId": "share_invoice_api_v1_sales__invoice_id__share_post",
        "parameters": [
          {
            "in": "path",
            "name": "invoice_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Invoice Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ShareOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Share Invoice",
        "tags": [
          "sales"
        ]
      }
    },
    "/api/v1/stocktakes": {
      "get": {
        "operationId": "list_stocktakes_api_v1_stocktakes_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/StocktakeListOut"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Stocktakes",
        "tags": [
          "stocktake"
        ]
      },
      "post": {
        "operationId": "start_stocktake_api_v1_stocktakes_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/StocktakeCreate"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/StocktakeOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Start Stocktake",
        "tags": [
          "stocktake"
        ]
      }
    },
    "/api/v1/stocktakes/{stocktake_id}": {
      "get": {
        "operationId": "get_stocktake_api_v1_stocktakes__stocktake_id__get",
        "parameters": [
          {
            "in": "path",
            "name": "stocktake_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Stocktake Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/StocktakeOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Get Stocktake",
        "tags": [
          "stocktake"
        ]
      }
    },
    "/api/v1/stocktakes/{stocktake_id}/apply": {
      "post": {
        "operationId": "apply_stocktake_api_v1_stocktakes__stocktake_id__apply_post",
        "parameters": [
          {
            "in": "path",
            "name": "stocktake_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Stocktake Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ApplyOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Apply Stocktake",
        "tags": [
          "stocktake"
        ]
      }
    },
    "/api/v1/stocktakes/{stocktake_id}/cancel": {
      "post": {
        "operationId": "cancel_stocktake_api_v1_stocktakes__stocktake_id__cancel_post",
        "parameters": [
          {
            "in": "path",
            "name": "stocktake_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Stocktake Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/StocktakeOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Cancel Stocktake",
        "tags": [
          "stocktake"
        ]
      }
    },
    "/api/v1/stocktakes/{stocktake_id}/lines": {
      "get": {
        "operationId": "list_lines_api_v1_stocktakes__stocktake_id__lines_get",
        "parameters": [
          {
            "in": "path",
            "name": "stocktake_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Stocktake Id",
              "type": "string"
            }
          },
          {
            "in": "query",
            "name": "q",
            "required": false,
            "schema": {
              "anyOf": [
                {
                  "maxLength": 100,
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "title": "Q"
            }
          },
          {
            "in": "query",
            "name": "only_uncounted",
            "required": false,
            "schema": {
              "default": false,
              "title": "Only Uncounted",
              "type": "boolean"
            }
          },
          {
            "in": "query",
            "name": "page",
            "required": false,
            "schema": {
              "default": 1,
              "minimum": 1,
              "title": "Page",
              "type": "integer"
            }
          },
          {
            "in": "query",
            "name": "page_size",
            "required": false,
            "schema": {
              "default": 50,
              "maximum": 100,
              "minimum": 1,
              "title": "Page Size",
              "type": "integer"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/LineListOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Lines",
        "tags": [
          "stocktake"
        ]
      }
    },
    "/api/v1/stocktakes/{stocktake_id}/lines/{line_id}": {
      "put": {
        "operationId": "count_line_api_v1_stocktakes__stocktake_id__lines__line_id__put",
        "parameters": [
          {
            "in": "path",
            "name": "stocktake_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Stocktake Id",
              "type": "string"
            }
          },
          {
            "in": "path",
            "name": "line_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Line Id",
              "type": "string"
            }
          }
        ],
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/LineCount"
              }
            }
          },
          "required": true
        },
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/LineOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Count Line",
        "tags": [
          "stocktake"
        ]
      }
    },
    "/api/v1/stocktakes/{stocktake_id}/review": {
      "get": {
        "operationId": "review_stocktake_api_v1_stocktakes__stocktake_id__review_get",
        "parameters": [
          {
            "in": "path",
            "name": "stocktake_id",
            "required": true,
            "schema": {
              "format": "uuid",
              "title": "Stocktake Id",
              "type": "string"
            }
          }
        ],
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ReviewOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Review Stocktake",
        "tags": [
          "stocktake"
        ]
      }
    },
    "/api/v1/tenants": {
      "post": {
        "description": "Onboard a new workspace: tenant + OWNER membership in one transaction.\n\nThe caller always becomes the owner of what *they* create. No parameter\nlets a client attach itself to a workspace that already exists.",
        "operationId": "create_tenant_api_v1_tenants_post",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/CreateTenantRequest"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/CreateTenantResponse"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Create Tenant",
        "tags": [
          "tenants"
        ]
      }
    },
    "/api/v1/tenants/current": {
      "get": {
        "operationId": "current_tenant_api_v1_tenants_current_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/TenantOut"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Current Tenant",
        "tags": [
          "tenants"
        ]
      },
      "patch": {
        "operationId": "update_current_tenant_api_v1_tenants_current_patch",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/UpdateTenantRequest"
              }
            }
          },
          "required": true
        },
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/TenantOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Update Current Tenant",
        "tags": [
          "tenants"
        ]
      }
    },
    "/api/v1/tenants/current/backup": {
      "delete": {
        "operationId": "stop_backup_api_v1_tenants_current_backup_delete",
        "responses": {
          "204": {
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Stop Backup",
        "tags": [
          "backup"
        ]
      },
      "get": {
        "operationId": "get_backup_api_v1_tenants_current_backup_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/BackupStatusOut"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Get Backup",
        "tags": [
          "backup"
        ]
      },
      "put": {
        "operationId": "set_backup_address_api_v1_tenants_current_backup_put",
        "requestBody": {
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/BackupSettingsIn"
              }
            }
          },
          "required": true
        },
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/BackupStatusOut"
                }
              }
            },
            "description": "Successful Response"
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/HTTPValidationError"
                }
              }
            },
            "description": "Validation Error"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Set Backup Address",
        "tags": [
          "backup"
        ]
      }
    },
    "/api/v1/tenants/current/backup/send": {
      "post": {
        "operationId": "send_backup_now_api_v1_tenants_current_backup_send_post",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/BackupStatusOut"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Send Backup Now",
        "tags": [
          "backup"
        ]
      }
    },
    "/api/v1/tenants/current/members": {
      "get": {
        "description": "Members of the current workspace, scoped by RLS as well as by predicate.",
        "operationId": "list_current_members_api_v1_tenants_current_members_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "items": {
                    "$ref": "#/components/schemas/TenantMemberOut"
                  },
                  "title": "Response List Current Members Api V1 Tenants Current Members Get",
                  "type": "array"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Current Members",
        "tags": [
          "tenants"
        ]
      }
    },
    "/api/v1/tenants/current/permissions": {
      "get": {
        "description": "What the caller's role may do here, straight from the policy module.",
        "operationId": "current_permissions_api_v1_tenants_current_permissions_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "items": {
                    "type": "string"
                  },
                  "title": "Response Current Permissions Api V1 Tenants Current Permissions Get",
                  "type": "array"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "Current Permissions",
        "tags": [
          "tenants"
        ]
      }
    },
    "/api/v1/units": {
      "get": {
        "operationId": "list_units_api_v1_units_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "items": {
                    "$ref": "#/components/schemas/UnitOut"
                  },
                  "title": "Response List Units Api V1 Units Get",
                  "type": "array"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "security": [
          {
            "HTTPBearer": []
          }
        ],
        "summary": "List Units",
        "tags": [
          "catalog"
        ]
      }
    },
    "/health": {
      "get": {
        "operationId": "liveness_health_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "additionalProperties": {
                    "type": "string"
                  },
                  "title": "Response Liveness Health Get",
                  "type": "object"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "summary": "Liveness",
        "tags": [
          "health"
        ]
      }
    },
    "/health/ready": {
      "get": {
        "operationId": "readiness_health_ready_get",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "additionalProperties": {
                    "type": "string"
                  },
                  "title": "Response Readiness Health Ready Get",
                  "type": "object"
                }
              }
            },
            "description": "Successful Response"
          }
        },
        "summary": "Readiness",
        "tags": [
          "health"
        ]
      }
    }
  }
}
````
<!-- handoff:contract-after:end -->

<!-- handoff:end -->
