"""Optional live-provider tests. Disabled unless credentials are opted in."""

from __future__ import annotations

import pytest

from app.core.config import get_settings
from app.llm.client import OpenAICompatibleLlmClient, create_llm_client
from app.llm.prompts import PROMPT_KNOWLEDGE_QUERY_V1
from app.llm.schemas import KnowledgeQueryOutput
from app.llm.structured import complete_structured
from app.llm.types import LlmRequest

settings = get_settings()

pytestmark = pytest.mark.skipif(
    settings.is_test or not settings.llm_live_tests or not (settings.llm_api_key or "").strip(),
    reason="Live LLM tests require a non-test environment, LLM_LIVE_TESTS=true, and LLM_API_KEY",
)


def test_live_openai_compatible_knowledge_query() -> None:
    client = create_llm_client(settings)
    assert isinstance(client, OpenAICompatibleLlmClient)
    parsed, result = complete_structured(
        client,
        LlmRequest(
            agent_name="knowledge_retrieval",
            prompt_version=PROMPT_KNOWLEDGE_QUERY_V1,
            system_prompt='Return JSON {"query": "..."} only.',
            user_prompt='<<<BEGIN_DATA type="intake">>>{"chief_complaint": "fever"}<<<END_DATA>>>',
        ),
        KnowledgeQueryOutput,
        max_attempts=2,
    )
    assert len(parsed.query) >= 3
    assert result.model
