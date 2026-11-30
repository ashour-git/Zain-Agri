# Test cases: Safe retries for customer payments and sales returns (001-idempotent-payments-returns)

- Spec: `specs/001-idempotent-payments-returns/spec.md` · Branch: feat/idempotent-payments-returns · Jira: None
- Environment: local (API port 8000 via `run.py`, web `next start -p 3200`) or production after deploy · Build: to confirm
- Last updated: 2026-11-16, from spec-kit-dev run 01

## Coverage by story

| Story | Priority | Source | Test cases | Status |
|---|---|---|---|---|
| US1 Payments once | P1 | Independent test | US1-TC-01 | Covered |
| | | US1-AS1 new payment saved | US1-TC-02 | Covered |
| | | US1-AS2 same request replays | US1-TC-03 | Covered |
| | | US1-AS3 same key, other amount | US1-TC-04 | Covered |
| | | US1-AS4 same key, other customer | US1-TC-05 | Covered |
| | | US1-AS5 no key keeps today's behaviour | US1-TC-06 | Covered |
| | | US1-AS6 simultaneous duplicates | US1-TC-07 | Covered |
| | | US1-AS7 another shop, same key | US1-TC-08 | Covered |
| | | US1-AS8 key length limits | US1-TC-09 | Covered |
| | | Edge: letter case, note, first attempt refused | US1-TC-10 | Covered |
| US2 Returns once | P1 | Independent test | US2-TC-01 | Covered |
| | | US2-AS1 new return saved | US2-TC-02 | Covered |
| | | US2-AS2 same request replays | US2-TC-03 | Covered |
| | | US2-AS3 same key, other lines | US2-TC-04 | Covered |
| | | US2-AS4 same key, other invoice | US2-TC-05 | Covered |
| | | US2-AS5 no key keeps today's behaviour | US2-TC-06 | Covered |
| | | US2-AS6 simultaneous duplicates | US2-TC-07 | Covered |
| | | US2-AS7 cashier refused | US2-TC-08 | Covered |
| | | US2-AS8 another shop, same key | US2-TC-09 | Covered |
| | | Edge: replay after later returns; first attempt refused | US2-TC-10 | Covered |
| US3 Screens send a key | P2 | Independent test | US3-TC-01 | Covered |
| | | US3-AS1, AS2 retry keeps the key | US3-TC-02 | Covered |
| | | US3-AS3 next payment gets a new key | US3-TC-03 | Covered |
| | | US3-AS4 return dialog | US3-TC-04 | Covered |
| | | US3-AS5 changed request gets a new key | US3-TC-05 | Covered |
| Cross-story | | Edge: records saved before the change | X-TC-01 | Covered |
| Cross-story | | SC-001 2/5/10 repeats | X-TC-02 | Covered |
| Cross-story | | SC-002 simultaneous submissions | US1-TC-07, US2-TC-07 | Covered |
| Cross-story | | SC-003 replay at least as fast | X-TC-03 | Covered |
| Cross-story | | SC-004 keyless callers unchanged | US1-TC-06, US2-TC-06 | Covered |

## Test data

| Name | Setup |
|---|---|
| Shop X, Shop Y | Two shops, each with an owner account |
| Customer A «الحاج سيد» | Shop X customer who owes 300 (opening balance by the owner) |
| Customer B «مزرعة الأمل» | Shop X customer with balance 0 |
| Product «سماد يوريا» | Shop X product, price 450, 20 pieces in stock |
| Invoice 1, Invoice 2 | Shop X sales of 4 pieces each of «سماد يوريا» |
| Cashier C | Shop X member with the cashier role |
| Key K1, K2 | Any two different texts of 16 to 80 characters |

## US1 Payments once (P1)

### US1-TC-01 One payment survives a double send · Independent test · workflow · P1
- Given: owner of Shop X; Customer A owes 300
- When: the same payment of 100 with key K1 is sent twice
- Then: the statement shows one payment line of 100; the balance is 200
- Data: Shop X, Customer A, K1

### US1-TC-02 New payment is saved · US1-AS1, FR-001 · happy path · P1
- Given: Customer A owes 300
- When: a payment of 100 is sent with key K1
- Then: answer 201; one new payment line; balance 200
- Data: Customer A, K1

### US1-TC-03 Same request is replayed · US1-AS2, FR-004 · business rule · P1
- Given: US1-TC-02 done
- When: the identical request is sent again
- Then: answer 200 with Customer A and balance 200; no new statement line; no new audit entry
- Data: Customer A, K1

### US1-TC-04 Same key, different amount · US1-AS3, FR-005 · negative · P1
- Given: K1 was used for a payment of 100
- When: a payment of 150 is sent with K1
- Then: answer 422 «هذا الطلب أُرسل من قبل ببيانات مختلفة.»; balance unchanged
- Data: Customer A, K1

### US1-TC-05 Same key, different customer · US1-AS4, FR-005 · negative · P1
- Given: K1 was used for Customer A
- When: a payment for Customer B is sent with K1
- Then: answer 422; Customer B's statement unchanged
- Data: Customer A, Customer B, K1

### US1-TC-06 No key keeps today's behaviour · US1-AS5, FR-007, SC-004 · regression · P1
- Given: Customer A owes 300
- When: the same payment of 50 without a key is sent twice
- Then: both are saved (two payment lines); balance 200
- Data: Customer A

### US1-TC-07 Simultaneous duplicates · US1-AS6, FR-006, SC-002 · business rule · P1
- Given: Customer A owes 300
- When: two identical payments of 100 with K2 arrive at the same moment
- Then: exactly one payment line; both answers show Customer A
- Data: Customer A, K2

### US1-TC-08 Another shop with the same key · US1-AS7, FR-008 · permissions · P1
- Given: Shop X used K1 for a payment
- When: Shop Y's owner records a payment for a Shop Y customer with K1
- Then: answer 201; Shop X's data is not returned or changed
- Data: Shop X, Shop Y, K1

### US1-TC-09 Key length limits · US1-AS8 · boundary · P1

| Key length | Expected |
|---|---|
| 15 | 422, nothing written |
| 16 | 201 |
| 80 | 201 |
| 81 | 422, nothing written |

- Given: Customer A owes 300
- When: a payment is sent with each key length above
- Then: as in the table
- Data: Customer A

### US1-TC-10 Edge cases · Edge cases (US1) · negative · P1
- Given: Customer A owes 300
- When: (a) K1 and K1 in another letter case are used for two payments; (b) the same key is resent with a different note; (c) a first attempt for a missing customer uses K2, then a valid payment uses K2
- Then: (a) both saved; (b) 422; (c) the first answer is 404 and the second payment is saved (201)
- Data: Customer A, K1, K2

## US2 Returns once (P1)

### US2-TC-01 One return survives a double send · Independent test · workflow · P1
- Given: owner of Shop X; Invoice 1 with 4 pieces
- When: the same return of 1 piece with key K1 is sent twice
- Then: one return number exists; stock grew by 1 once
- Data: Invoice 1, K1

### US2-TC-02 New return is saved · US2-AS1, FR-002 · happy path · P1
- Given: Invoice 1 with 4 pieces
- When: a return of 1 piece is sent with K1
- Then: answer 201 with return number N; stock +1
- Data: Invoice 1, K1

### US2-TC-03 Same request is replayed · US2-AS2, FR-004 · business rule · P1
- Given: US2-TC-02 done
- When: the identical request is sent again
- Then: answer 200 with return number N and the same totals; no new return, stock movement, statement line, or audit entry
- Data: Invoice 1, K1

### US2-TC-04 Same key, different lines · US2-AS3, FR-005 · negative · P1
- Given: K1 was used to return 1 piece
- When: a return of 2 pieces is sent with K1
- Then: answer 422; nothing written
- Data: Invoice 1, K1

### US2-TC-05 Same key, different invoice · US2-AS4, FR-005 · negative · P1
- Given: K1 was used on Invoice 1
- When: a return on Invoice 2 is sent with K1
- Then: answer 422; Invoice 2 unchanged
- Data: Invoice 1, Invoice 2, K1

### US2-TC-06 No key keeps today's behaviour · US2-AS5, FR-007, SC-004 · regression · P1
- Given: Invoice 2 with 4 pieces
- When: a return of 3 pieces without a key is sent twice
- Then: the first is saved; the second is refused because only 1 piece is left
- Data: Invoice 2

### US2-TC-07 Simultaneous duplicates · US2-AS6, FR-006, SC-002 · business rule · P1
- Given: Invoice 1 with pieces left
- When: two identical returns with K2 arrive at the same moment
- Then: exactly one return; both answers carry its number
- Data: Invoice 1, K2

### US2-TC-08 Cashier is refused · US2-AS7 · permissions · P1
- Given: Cashier C signed in
- When: Cashier C sends a return with any key
- Then: answer 403; nothing written
- Data: Cashier C, Invoice 1

### US2-TC-09 Another shop with the same key · US2-AS8, FR-008 · permissions · P1
- Given: Shop X used K1 for a return
- When: Shop Y's owner returns from a Shop Y invoice with K1
- Then: answer 201
- Data: Shop X, Shop Y, K1

### US2-TC-10 Edge cases · Edge cases (US2) · negative · P1
- Given: Invoice 1
- When: (a) after a keyed return, another return is made, then the first request is resent; (b) a first attempt asks for more pieces than sold with K2, then a valid return uses K2
- Then: (a) the answer is the original return; (b) the first is refused (422) and the second is saved (201)
- Data: Invoice 1, K2

## US3 Screens send a key (P2)

### US3-TC-01 Double submit from the payment dialog · Independent test · workflow · P2
- Given: owner on Customer A's statement, network throttled so the answer is slow. QE to confirm how it simulates a lost answer
- When: they record a payment and submit it again before the first answer arrives
- Then: the statement shows one payment
- Data: Customer A

### US3-TC-02 Retry keeps the key · US3-AS1, US3-AS2, FR-009 · business rule · P2
- Given: the payment dialog is open
- When: the first submission's answer is lost and the user submits again without changes
- Then: both requests carry the same key; one payment exists
- Data: Customer A

### US3-TC-03 Next payment gets a new key · US3-AS3 · workflow · P2
- Given: a payment was saved
- When: the user opens the dialog again and records another payment
- Then: the second payment is saved too
- Data: Customer A

### US3-TC-04 Return dialog · US3-AS4 · workflow · P2
- Given: owner on Invoice 1
- When: they submit a return twice, then later record another return
- Then: the double submit leaves one return; the later return is saved
- Data: Invoice 1

### US3-TC-05 Changed request after a failure · US3-AS5 · business rule · P2
- Given: a payment submission failed
- When: the user changes the amount and submits again
- Then: the payment is saved and is not refused as a reused key
- Data: Customer A

## Cross-story

### X-TC-01 Records saved before the change · Edge case (cross-story) · regression · P1
- Given: payments and returns saved before this release
- When: their statements and invoices are opened and new keyed requests are made
- Then: everything shows as before; no new request is matched to an old record
- Data: any existing shop

### X-TC-02 Many repeats · SC-001 · non-functional · P1

| Sends with one key | Expected records |
|---|---|
| 2 | 1 |
| 5 | 1 |
| 10 | 1 |

- Given: Customer A; Invoice 1
- When: the same payment (and the same return) is sent that many times with one key
- Then: as in the table
- Data: Customer A, Invoice 1

### X-TC-03 Replay speed · SC-003 · non-functional · P2
- Given: a saved keyed payment
- When: the same request is sent again
- Then: the replay is answered no slower than the original request
- Data: Customer A

## Results

| Case | Run 1 | Run 2 | Notes |
|---|---|---|---|
| US1-TC-01 | | | |

✔ pass · ✖ fail · ⏸ blocked · empty = not run.

Per story: US1 · US2 · US3

## Questions for the PO

1. Replaying a payment shows the customer's balance as it is now, not as it was right after the
   original payment (US1-TC-03). Assumed acceptable, because the response is the customer and not a receipt.
2. Customer corrections are left out of this change (spec Assumptions). Confirm they are not needed.
3. US3-TC-01: QE to confirm how it simulates a lost answer, for example by network throttling in the browser.

## Defects

Track in the team's usual place. This run has no Jira ticket.
