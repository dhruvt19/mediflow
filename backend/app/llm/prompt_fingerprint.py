"""Stable fingerprints of rendered LLM prompts (AUD-023).

A prompt version names one exact prompt. The fingerprint is the SHA-256 of
everything that defines what the model is asked: agent, system text, user
text (data layout included) and output schema. ``tests/test_prompt_version_lock.py``
renders every production prompt from fixed synthetic inputs and compares its
fingerprint with ``tests/prompt_versions.lock.json``, so a prompt cannot change
while keeping its version.
"""

from __future__ import annotations

import hashlib
import json

from app.llm.types import LlmRequest


def template_sha256(request: LlmRequest) -> str:
    """SHA-256 of the prompt *template*: identical for every request of one version.

    Covers agent, version, system text and output schema, never the user
    prompt, which holds the request's data. Stored with each AI artefact.
    """

    material = json.dumps(
        {
            "agent_name": request.agent_name,
            "prompt_version": request.prompt_version,
            "system_prompt": request.system_prompt,
            "output_schema": request.output_schema,
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def prompt_fingerprint(request: LlmRequest) -> str:
    """SHA-256 over the prompt as sent; identical prompts always match."""

    material = json.dumps(
        {
            "agent_name": request.agent_name,
            "system_prompt": request.system_prompt,
            "user_prompt": request.user_prompt,
            "output_schema": request.output_schema,
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
