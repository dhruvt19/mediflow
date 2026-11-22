"""Verify arrival spacing includes execution time and never adds an extra dispatch."""

import pytest

from phase12_e2e.release_pacing import RequestSchedule


def test_spacing_waits_only_until_the_next_start() -> None:
    now = [10.0]
    waits = []

    def advance(seconds: float) -> None:
        waits.append(seconds)
        now[0] += seconds

    schedule = RequestSchedule(20, clock=lambda: now[0], sleep=advance)
    schedule.wait()
    now[0] += 5
    schedule.wait()
    assert waits == [15]
    now[0] += 25
    schedule.wait()
    assert waits == [15]


def test_nonpositive_interval_rejected() -> None:
    with pytest.raises(ValueError):
        RequestSchedule(0)
