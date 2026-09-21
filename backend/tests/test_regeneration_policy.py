"""Unit tests for bounded-regeneration policy."""

from __future__ import annotations

import pytest

from app.core.exceptions import WorkflowRegenerationLimitReachedError
from app.services.regeneration_policy import RegenerationPolicy


def test_policy_allows_regeneration_until_limit() -> None:
    policy = RegenerationPolicy(2)
    policy.ensure_can_regenerate(0)
    policy.ensure_can_regenerate(1)
    with pytest.raises(WorkflowRegenerationLimitReachedError) as exc:
        policy.ensure_can_regenerate(2)
    assert exc.value.error_code == "workflow_regeneration_limit_reached"
