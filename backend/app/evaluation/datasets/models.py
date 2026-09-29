"""Versioned evaluation dataset models."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.evaluation.taxonomy import CaseType


class EvaluationCase(BaseModel):
    """One synthetic case. ``input`` and ``expected`` are evaluator-specific."""

    case_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")
    case_type: CaseType
    tags: list[str] = Field(min_length=1)
    input: dict[str, Any]
    expected: dict[str, Any]
    metadata: dict[str, Any]

    @field_validator("metadata")
    @classmethod
    def _synthetic_only(cls, value: dict[str, Any]) -> dict[str, Any]:
        if value.get("synthetic") is not True or value.get("deidentified") is not True:
            raise ValueError("metadata.synthetic and metadata.deidentified must be true")
        return value

    def has_tag(self, tag: str) -> bool:
        return tag in self.tags


class EvaluationDataset(BaseModel):
    """A named, versioned collection of evaluation cases."""

    name: str = Field(min_length=1, max_length=80)
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    description: str = ""
    cases: list[EvaluationCase] = Field(min_length=1)

    @field_validator("cases")
    @classmethod
    def _unique_ids(cls, cases: list[EvaluationCase]) -> list[EvaluationCase]:
        seen: set[str] = set()
        for case in cases:
            if case.case_id in seen:
                raise ValueError(f"duplicate case_id: {case.case_id}")
            seen.add(case.case_id)
        return cases

    def cases_with_tag(self, tag: str) -> list[EvaluationCase]:
        return [case for case in self.cases if case.has_tag(tag)]
