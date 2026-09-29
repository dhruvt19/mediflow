"""Phase 10 evaluation framework.

Read-only measurement of retrieval, grounding, citations, documentation,
safety, prompt injection, and regeneration. Production workflow state is
never mutated. Ground truth is the versioned dataset plus Phase 6
grounding rules, not another model.

What is evaluated
    Retrieval rankings, documentation drafts, citations, claim support,
    clinical safety boundaries, prompt-injection compliance, and
    regeneration diffs.

Ground truth
    Human-authored dataset cases and the Phase 5 golden chunk labels.
    ``app.llm.grounding`` remains the authority for whether a claimed fact
    is allowed. LLM-as-judge is optional, supplementary, and cannot
    override a hard safety failure.

Reproducibility
    Every run records dataset version, corpus version, model identifiers,
    prompt versions, and evaluator version. Deterministic runs score
    captured outputs and do not call Groq. Live Documentation Agent
    evaluation is a separate opt-in command and is not part of the workflow.
"""

from app.evaluation.version import EVALUATOR_VERSION

__all__ = ["EVALUATOR_VERSION"]
