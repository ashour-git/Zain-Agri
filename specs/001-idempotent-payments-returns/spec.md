# Feature Specification: Safe retries for customer payments and sales returns

**Feature Branch**: `feat/idempotent-payments-returns`
**Created**: 2026-11-16
**Status**: Draft
**Input**: User description: "add idempotency keys to customer payments and sales returns"

## Clarifications

### Session 2026-11-16

- Q: Must every caller send a key, or is it optional? A: Optional on the API, so existing
  callers keep working. A new required input would be a breaking change. The shop's own
  screens always send one.
- Q: What does a repeated request with the same key return? A: The original result with
  status 200 instead of 201, and nothing new is written. For a payment that is the customer
  with their current balance; for a return, the original return document.
- Q: Same key, different content (another amount, customer, invoice, or lines)? A: It is refused
  with 422 and the existing message «هذا الطلب أُرسل من قبل ببيانات مختلفة.», the same as sales.
- Q: How long is a key remembered? A: For as long as the payment or return exists, because
  the key is stored on it. Keys never expire.
- Q: Are payment keys and return keys one shared space? A: No. Each kind keeps its own keys
  per shop, the same way sales already do; a key used for a payment can still be used for a
  return.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Record a customer payment once, even when the network retries (Priority: P1)

A cashier records money a credit customer paid. The connection drops after the tap, and the
screen or the cashier sends the same payment again. The customer's account must show the
payment once.

**Why this priority**: A doubled payment lowers what the customer owes without any warning. The shop
loses real money and the statement is wrong.

**Independent Test**: Send the same payment twice with one key and check the statement has
one «تحصيل» line and the balance moved once.

**Acceptance Scenarios**:

1. **Given** a customer who owes 300, **When** a cashier records a payment of 100 with a new
   key, **Then** it is saved (201), the statement gains one payment line, and the balance is 200.
2. **Given** that payment was saved, **When** the same request (same key, customer, amount,
   note) is sent again, **Then** the answer is 200 with the customer and balance 200, and no
   second payment line or audit entry is written.
3. **Given** a key already used for a payment of 100, **When** a payment of 150 is sent with that
   key, **Then** it is refused with 422 and the message «هذا الطلب أُرسل من قبل ببيانات مختلفة.»,
   and nothing is written.
4. **Given** a key already used for customer A, **When** a payment for customer B is sent with
   that key, **Then** it is refused with 422 and nothing is written.
5. **Given** a payment request without a key, **When** it is sent twice, **Then** both are saved.
   Callers that send no key keep today's behaviour.
6. **Given** two identical requests with one key arriving at the same moment, **When** both are
   processed, **Then** exactly one payment is saved and both answers carry the same customer.
7. **Given** shop X used a key, **When** shop Y sends a payment with the same key, **Then** shop
   Y's payment is saved normally; shop X's record is neither returned nor affected.
8. **Given** a key shorter than 16 or longer than 80 characters, **When** the payment is sent,
   **Then** it is refused with 422 (validation) and nothing is written.

---

### User Story 2 - Record a sales return once, even when the network retries (Priority: P1)

An owner or manager records goods a customer brought back. A retry must not refund the money
twice or put the stock back twice.

**Why this priority**: A doubled return hands out cash twice, cuts the customer's debt twice,
and inflates stock.

**Independent Test**: Send the same return twice with one key; check one return number, one
stock movement per batch, and one credit reduction.

**Acceptance Scenarios**:

1. **Given** an invoice with a line of 4 pieces, **When** a manager returns 1 piece with a new
   key, **Then** return number N is saved (201) and the stock grows by 1.
2. **Given** that return was saved, **When** the same request (same key, invoice, lines,
   reason) is sent again, **Then** the answer is 200 with return number N and the same totals,
   and no new return, stock movement, statement line, or audit entry is written.
3. **Given** a key already used for a return of 1 piece, **When** a return of 2 pieces is sent
   with that key, **Then** it is refused with 422 and nothing is written.
4. **Given** a key already used on invoice A, **When** a return on invoice B is sent with that
   key, **Then** it is refused with 422 and nothing is written.
5. **Given** a return request without a key, **When** it is sent twice, **Then** both are
   processed as today, and what is left to return limits the second.
6. **Given** two identical return requests with one key arriving at the same moment, **When**
   both are processed, **Then** exactly one return is saved and both answers carry its number.
7. **Given** a cashier without refund permission, **When** they send a return with any key,
   **Then** it is refused with 403 as today, and a key never reveals another user's return.
8. **Given** shop X used a key for a return, **When** shop Y sends a return with the same key,
   **Then** shop Y's return is processed normally.

---

### User Story 3 - The shop's screens send a key automatically (Priority: P2)

The payment dialog on a customer's statement and the return dialog on an invoice create one
key when they open and reuse it for every retry of that same submission. The dialog uses a fresh key
after a successful save.

**Why this priority**: The protection only helps when the shop's own screens use it. Users
never see or type a key.

**Independent Test**: Open the payment dialog, submit while the first answer is lost or
submit twice, and check the statement shows one payment.

**Acceptance Scenarios**:

1. **Given** the payment dialog is open, **When** the user submits, **Then** the request carries
   a key created when the dialog opened.
2. **Given** a submission failed or its answer was lost, **When** the user presses the button
   again without changing anything, **Then** the same key is sent and only one payment exists.
3. **Given** a payment was saved, **When** the user opens the dialog again for another payment,
   **Then** a new key is used, so the second payment is saved too.
4. **Given** the return dialog is open, **When** the user submits and retries, **Then** the
   same key is sent each time and only one return exists; after a success the next return uses
   a new key.
5. **Given** the user changed the amount or lines after a failed attempt, **When** they submit
   again, **Then** a new key is used, so the changed request is not refused as a reused key.

### Edge Cases

- US1: A key that only differs in letter case is a different key, because keys are compared exactly.
- US1: The note is part of the request; resending with a different note is a different request and gets 422.
- US2: A replay is answered with the original return, even after later returns on the same
  invoice.
- US2: A request with a key whose first attempt was refused (for example, too many pieces) is not
  remembered; correcting the request with the same key is processed normally.
- US1: A request whose first attempt was refused (for example, customer not found) is not remembered.
- Cross-story: Keys created before this change do not exist; payments and returns saved before
  it have no key and are never matched.

**US1 corner checklist**
- Input: Added (US1-AS8, edge case "letter case", edge case "note")
- Access: Added (US1-AS7; an existing permission check is unchanged: payments need sales.operate)
- Limits: Added (US1-AS8; 16 to 80 characters, the same limits as sales keys)
- States: Added (US1-AS2, US1-AS3, US1-AS4, edge case "first attempt refused")
- Dependencies: N/A. The story uses only the shop's own database
- Repetition: Added (US1-AS2, US1-AS5, US1-AS6)
- Transitions: N/A. A payment has no states to move between
- Side effects: Added (US1-AS2: no second statement line or audit entry)
- Lists: N/A. The story returns one customer, no list
- Time: Assumption (Clarifications; keys never expire because they live on the payment row)
- Locale: Added (US1-AS3; the refusal message is the existing Arabic one)
- Accessibility: N/A. API behaviour; the dialog is covered by US3
- Existing data: Added (cross-story edge case "saved before this change")

**US2 corner checklist**
- Input: Added (US2-AS3, US2-AS4)
- Access: Added (US2-AS7, US2-AS8)
- Limits: Assumption (US2-AS1; the same 16 to 80 character key limits as sales and payments)
- States: Added (US2-AS2, US2-AS3, edge cases "replay after later returns", "first attempt refused")
- Dependencies: N/A. The story uses only the shop's own database
- Repetition: Added (US2-AS2, US2-AS5, US2-AS6)
- Transitions: Added (US2-AS5; what is left to return still limits a keyless retry)
- Side effects: Added (US2-AS2: no new stock movement, statement line, or audit entry)
- Lists: N/A. The story returns one return document
- Time: Assumption (Clarifications; keys never expire)
- Locale: Added (US2-AS3; the existing Arabic refusal message)
- Accessibility: N/A. API behaviour; the dialog is covered by US3
- Existing data: Added (cross-story edge case "saved before this change")

**US3 corner checklist**
- Input: Added (US3-AS5)
- Access: N/A. The dialogs keep their existing permission rules
- Limits: Assumption (US3-AS1; keys are generated in the browser with the same format as the counter's sale keys, within 16 to 80 characters)
- States: Added (US3-AS2, US3-AS3)
- Dependencies: Added (US3-AS2; a lost answer is retried with the same key)
- Repetition: Added (US3-AS2, US3-AS4)
- Transitions: Added (US3-AS3, US3-AS4; a fresh key after a success)
- Side effects: Added (US3-AS2; one payment or return only)
- Lists: N/A. No list in the dialogs
- Time: N/A. A key lives as long as the open dialog
- Locale: N/A. The key is invisible; existing Arabic messages are unchanged
- Accessibility: N/A. No visible change to the dialogs
- Existing data: N/A. Nothing stored in the browser

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The payment endpoint MUST accept an optional idempotency key of 16 to 80 characters.
- **FR-002**: The return endpoint MUST accept an optional idempotency key of 16 to 80 characters.
- **FR-003**: For a request with a key, the system MUST remember the key and a fingerprint of
  the request (target customer or invoice plus the body without the key) in the same
  transaction as the payment or return it creates.
- **FR-004**: A request whose key and fingerprint match a saved payment or return MUST return
  the original result with status 200 and MUST NOT write any payment, return, stock movement,
  statement line, or audit entry.
- **FR-005**: A request whose key matches but whose fingerprint differs MUST be refused with
  422 and the existing message for a reused key, and nothing is written.
- **FR-006**: Keys MUST be unique per shop and per kind (payments, returns), enforced by the
  database, so that two concurrent requests with one key produce exactly one record; the
  losing request MUST answer with the winner's result.
- **FR-007**: Requests without a key MUST behave exactly as before this change.
- **FR-008**: A key used by one shop MUST NOT affect or reveal anything in another shop.
- **FR-009**: The payment dialog and the return dialog MUST send one key per
  intended submission. The dialog keeps the key across retries of an unchanged request and
  replaces it after a success or when the request changes.
- **FR-010**: A failed attempt MUST NOT remember its key. Failures include validation, permission,
  not found, and too many pieces.

### Key Entities

- **Payment (statement line of kind payment)**: gains an optional idempotency key and request
  fingerprint, unique per shop among keyed statement lines.
- **Sales return**: gains an optional idempotency key and request fingerprint, unique per shop
  among returns.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Sending the same payment or return 2, 5, or 10 times with one key always leaves
  exactly one payment or return.
- **SC-002**: Two simultaneous identical submissions leave exactly one record in 100% of test runs.
- **SC-003**: A repeated request is answered at least as fast as the original, so the user waits no longer.
- **SC-004**: Existing callers that send no key see no change in behaviour. All existing
  payment and return tests pass unchanged.

## Assumptions

- The behaviour mirrors the sales endpoint, which already has idempotency keys with the same key
  limits, the same refusal message, and 200 on replay.
- Customer corrections are out of scope because only the owner makes them and they are rare. They can use the same pattern later.
- Replaying a payment returns the customer's balance as it is now, which may differ from the
  balance right after the original payment if other activity happened since.
- The production database needs one additive migration that adds nullable columns and partial
  unique indexes. No existing row changes.
