"""AUD-028: a provider 429 is diagnosable from the JSON log line alone. Database-free.

The privacy formatter drops message text, so the log used to show only
``error_category: provider`` - a rate limit looked like any other failure.
"""

from __future__ import annotations

import json
import logging

import pytest
from pydantic import BaseModel

from app.core.exceptions import LlmRateLimitError
from app.core.logging import StructuredFormatter
from app.llm.fake import FakeLlmClient
from app.llm.structured import complete_structured
from app.llm.types import LlmRequest


class _Tiny(BaseModel):
    ok: bool


def test_a_rate_limit_is_identifiable_from_the_structured_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakeLlmClient(
        model_name="synthetic-model", fail_times=1, failure=LlmRateLimitError(retry_after=13)
    )
    request = LlmRequest(
        agent_name="documentation",
        prompt_version="documentation_draft.v2",
        system_prompt="system",
        user_prompt="PATIENT-TEXT-MUST-NOT-APPEAR",
    )

    with caplog.at_level(logging.WARNING), pytest.raises(LlmRateLimitError):
        complete_structured(client, request, _Tiny, max_attempts=1)

    record = next(r for r in caplog.records if getattr(r, "operation", None) == "llm.complete")
    line = json.loads(StructuredFormatter().format(record))
    assert line["error_code"] == "llm_rate_limited"
    assert line["error_type"] == "LlmRateLimitError"
    assert line["retry_after_seconds"] == 13.0
    assert line["agent"] == "documentation"
    assert line["prompt_version"] == "documentation_draft.v2"
    assert line["model"] == "synthetic-model"
    assert "PATIENT-TEXT-MUST-NOT-APPEAR" not in json.dumps(line)
