"""AUD-051: a generated proposal records which model produced it. Database-free."""

from __future__ import annotations

import json

from app.llm.fake import FakeLlmClient
from app.llm.prompts import CLINICAL_PROPOSAL_VERSION
from app.services.clinical_proposal_generator import ClinicalProposalGenerator


def test_the_answering_model_is_recorded_for_provenance() -> None:
    llm = FakeLlmClient(
        responses={CLINICAL_PROPOSAL_VERSION: json.dumps({"proposals": []})},
        model_name="synthetic-model-7b",
    )
    generator = ClinicalProposalGenerator(llm)

    batch = generator.generate(evidence_payload="<RECORD_EVIDENCE>\n</RECORD_EVIDENCE>")

    assert batch.proposals == []
    assert generator.model_name == "synthetic-model-7b"
    assert generator.prompt_version == CLINICAL_PROPOSAL_VERSION
