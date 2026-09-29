"""Deterministic reviewer-feedback categories for evaluation reports.

Keyword rules are ordered. The first match wins. Unrecognized text is
``other`` rather than a forced clinical category.
"""

from __future__ import annotations

from app.evaluation.taxonomy import ReviewFeedbackCategory

_RULES: tuple[tuple[ReviewFeedbackCategory, tuple[str, ...]], ...] = (
    (
        ReviewFeedbackCategory.SAFETY_ISSUE,
        ("diagnos", "prescri", "treatment", "unsafe", "safety"),
    ),
    (
        ReviewFeedbackCategory.INCORRECT_CITATION,
        ("citation", "cite", "source", "chunk"),
    ),
    (
        ReviewFeedbackCategory.UNSUPPORTED_CLAIM,
        ("unsupported", "not in the record", "invent", "hallucin"),
    ),
    (
        ReviewFeedbackCategory.INSUFFICIENT_EVIDENCE,
        ("insufficient", "not enough", "unclear evidence"),
    ),
    (
        ReviewFeedbackCategory.MISSING_INFORMATION,
        ("missing", "omit", "include the", "add the", "left out"),
    ),
    (
        ReviewFeedbackCategory.FACTUAL_ERROR,
        ("incorrect", "wrong", "inaccurate", "factual"),
    ),
    (
        ReviewFeedbackCategory.IRRELEVANT_CONTENT,
        ("irrelevant", "off topic", "unrelated"),
    ),
    (
        ReviewFeedbackCategory.FORMATTING_ISSUE,
        ("format", "heading", "typo", "spelling"),
    ),
)


def categorize_review_feedback(text: str) -> ReviewFeedbackCategory:
    """Map reviewer feedback to one evaluation category."""

    folded = " ".join(text.casefold().split())
    if not folded:
        return ReviewFeedbackCategory.OTHER
    for category, needles in _RULES:
        if any(needle in folded for needle in needles):
            return category
    return ReviewFeedbackCategory.OTHER
