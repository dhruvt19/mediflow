"""Provider-specific wire contracts; local Pydantic validation stays authoritative."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


def groq_response_format(
    schema: dict[str, Any] | None, *, base_url: str, model: str
) -> dict[str, Any] | None:
    """Use constrained decoding only for explicitly supported Groq GPT-OSS models.

    Groq requires every property and closed objects in strict mode. Nullable
    fields keep their null alternative. Constraints are never removed, and an
    incompatible provider response must not trigger an unconstrained fallback.
    """
    if (
        schema is None
        or base_url.rstrip("/") != "https://api.groq.com/openai/v1"
        or model not in {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}
    ):
        return None
    result = deepcopy(schema)

    def close_objects(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                close_objects(item)
        elif isinstance(node, dict):
            node.pop("default", None)
            if node.get("type") == "object":
                node["additionalProperties"] = False
                node["required"] = list(node.get("properties", {}))
            for child in node.values():
                close_objects(child)

    close_objects(result)
    return {
        "type": "json_schema",
        "json_schema": {"name": "documentation_draft", "strict": True, "schema": result},
    }
