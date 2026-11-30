"""Idempotency keys: what makes a retried request "the same request".

A client sends one key per intent and reuses it on every retry. The server
stores the key with a fingerprint of the request; the same key with the same
fingerprint replays the first result, the same key with another fingerprint is
refused (a client bug that must fail loudly, never a silent wrong answer).
"""

import hashlib
import json
import uuid
from typing import Any

from pydantic import BaseModel, Field

KEY_REUSED = "This request was already sent with different data"

# The same limits for every endpoint that accepts a key (sales, payments, returns).
KEY_MIN_LENGTH = 16
KEY_MAX_LENGTH = 80


def key_field() -> Any:
    """An optional request field for the key (16–80 characters)."""
    return Field(default=None, min_length=KEY_MIN_LENGTH, max_length=KEY_MAX_LENGTH)


def request_hash(payload: BaseModel, target_id: uuid.UUID | None = None) -> str:
    """SHA-256 of the request body (key excluded) and the record it acts on."""
    data = payload.model_dump(mode="json", exclude={"idempotency_key"})
    if target_id is not None:
        data = {"target": str(target_id), "body": data}
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
