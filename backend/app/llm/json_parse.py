"""Extract a JSON object from model text. Retries handle parse failures."""

from __future__ import annotations

import json
import re
from typing import Any

from app.core.exceptions import LlmSchemaError

_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


def parse_json_object(raw: str) -> dict[str, Any]:
    if raw is None or not str(raw).strip():
        raise LlmSchemaError("The language model returned an empty response.")
    text = str(raw).strip()
    fenced = _FENCE.search(text)
    if fenced:
        text = fenced.group(1).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise LlmSchemaError("The language model response was not valid JSON.") from None
        try:
            parsed = json.loads(text[start : end + 1])
        except (ValueError, RecursionError) as exc:
            raise LlmSchemaError("The language model response was not valid JSON.") from exc
    except (ValueError, RecursionError) as exc:
        # Python rejects oversized integer literals and excessive nesting with
        # exceptions other than JSONDecodeError. Keep these on the same bounded
        # schema-retry path rather than leaking them as unexpected failures.
        raise LlmSchemaError("The language model response was not valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise LlmSchemaError("The language model response was not a JSON object.")
    return parsed
