"""SEC-008 admission policy for encounter documents and intake requests.

Fixed contract budgets, like billing.MAX_LINES_PER_INVOICE, not deployment knobs.
A document accommodates four SOAP sections at the existing 8,000-character
summary-section allowance. Intake accommodates the six interview answers at
4,000 characters plus two 2,000-character concern/description allowances.
Six nesting levels cover structured_fields/symptom_intake/symptoms/item/list/value.
Sixteen reported items and 32 object keys leave room beyond current fixtures;
256 total entries prevent multiplication of those per-collection allowances.
The wire budget includes worst-case JSON Unicode escaping and bounded keys.
"""

from __future__ import annotations

import math
from typing import Annotated

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field

MAX_DOCUMENT_CHARS = 4 * 8000
MAX_INTAKE_TEXT_CHARS = 6 * 4000 + 2 * 2000
MAX_INTAKE_STRING_CHARS = 4000
MAX_INTAKE_KEY_CHARS = 64
MAX_INTAKE_LIST_ITEMS = 16
MAX_INTAKE_OBJECT_KEYS = 32
MAX_INTAKE_ENTRIES = 16 * 16
MAX_INTAKE_DEPTH = 6
MAX_CLINICAL_BODY_BYTES = MAX_DOCUMENT_CHARS * 12 + MAX_INTAKE_ENTRIES * (
    MAX_INTAKE_KEY_CHARS * 6 + 32
)


def validate_clinical_text(value: str) -> str:
    """Reject unencodable JSON escapes before PostgreSQL/AI receives text."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Clinical text must contain valid Unicode.") from None
    return value


ClinicalDocumentContent = Annotated[
    str,
    Field(min_length=1, max_length=MAX_DOCUMENT_CHARS),
    AfterValidator(validate_clinical_text),
]


def validate_intake_fields(value: object) -> object:
    """Bound JSON before recursive schema parsing or serialization; never truncate."""
    pending = [(value, 0)]
    entries = text_chars = 0
    while pending:
        item, depth = pending.pop()
        if isinstance(item, BaseModel):
            item = vars(item)
        entries += 1
        if entries > MAX_INTAKE_ENTRIES or depth > MAX_INTAKE_DEPTH:
            raise ValueError("Intake structure exceeds the permitted resource budget.")
        if isinstance(item, dict):
            if len(item) > MAX_INTAKE_OBJECT_KEYS:
                raise ValueError("Intake object exceeds the permitted field count.")
            for key, child in item.items():
                if not isinstance(key, str) or len(key) > MAX_INTAKE_KEY_CHARS:
                    raise ValueError("Intake field names exceed the permitted resource budget.")
                pending.append((child, depth + 1))
        elif isinstance(item, list | tuple):
            if len(item) > MAX_INTAKE_LIST_ITEMS:
                raise ValueError("Intake collection exceeds the permitted item count.")
            pending.extend((child, depth + 1) for child in item)
        elif isinstance(item, str):
            text_chars += len(item)
            if len(item) > MAX_INTAKE_STRING_CHARS or text_chars > MAX_INTAKE_TEXT_CHARS:
                raise ValueError("Intake text exceeds the permitted resource budget.")
            validate_clinical_text(item)
        elif item is None or isinstance(item, bool):
            continue
        elif isinstance(item, int):
            if item.bit_length() > MAX_INTAKE_STRING_CHARS * 3:
                raise ValueError("Intake numeric value exceeds the permitted resource budget.")
        elif isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError("Intake numbers must be finite.")
        else:
            raise ValueError("Intake fields must contain JSON-compatible values.")
    return value


BoundedIntakeFields = Annotated[dict[str, object], BeforeValidator(validate_intake_fields)]
