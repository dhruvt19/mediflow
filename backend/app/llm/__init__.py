"""Phase 6 LLM provider abstraction.

Agents depend on :class:`LlmClient`, never on a vendor SDK. The default
automated test client is :class:`FakeLlmClient`.
"""

from __future__ import annotations

from app.llm.client import LlmClient, OpenAICompatibleLlmClient, create_llm_client
from app.llm.fake import FakeLlmClient
from app.llm.types import LlmRequest, LlmResult, LlmUsage

__all__ = [
    "FakeLlmClient",
    "LlmClient",
    "LlmRequest",
    "LlmResult",
    "LlmUsage",
    "OpenAICompatibleLlmClient",
    "create_llm_client",
]
