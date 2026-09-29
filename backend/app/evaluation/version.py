"""Evaluator version. Bump when metric definitions change meaning."""

from __future__ import annotations

EVALUATOR_VERSION = "2.0.0"

NONDETERMINISM_NOTE = (
    "Deterministic runs score captured outputs and do not call Groq. "
    "temperature=0 does not guarantee identical live completions. "
    "Live retrieval depends on index contents and the model versions recorded "
    "on the run."
)
