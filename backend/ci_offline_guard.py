"""Fail closed on accidental live transports or unplanned skips in offline CI."""

from __future__ import annotations

import pytest

from phase12_e2e.fixtures import phase12_external_transport_guard  # noqa: F401

_unexpected_skips: list[str] = []
_OPTIONAL_ARCHIVE = (
    "tests/test_evaluation_dimensions.py::"
    "test_step5_aggregation_replays_the_real_artifact_with_unchanged_safety"
)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if report.skipped and report.nodeid != _OPTIONAL_ARCHIVE:
        _unexpected_skips.append(report.nodeid)


def pytest_sessionfinish(session: pytest.Session) -> None:
    if _unexpected_skips:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
        reporter = session.config.pluginmanager.get_plugin("terminalreporter")
        if reporter:
            reporter.write_line(
                "FAIL: unexpected offline test skips: " + ", ".join(_unexpected_skips)
            )
