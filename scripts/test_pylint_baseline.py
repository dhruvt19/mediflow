"""Preserve graph debt identity across Pylint traversal order without ignoring cycles."""

from __future__ import annotations

import unittest

from check_pylint_baseline import compare, normalize


class PylintCycleIdentityTests(unittest.TestCase):
    """A changed attachment/rotation is stable; changed edges, counts or errors fail."""

    def test_cycle_identity_preserves_all_regression_boundaries(self) -> None:
        original = {
            "path": "app/first.py",
            "symbol": "cyclic-import",
            "obj": "",
            "type": "refactor",
            "message": "Cyclic import (app.a -> app.b -> app.c)",
        }
        policy = {
            "diagnostics": [
                {"fingerprint": normalize(original)[0], "count": 1, "maximum_metric": None}
            ]
        }
        moved = dict(
            original, path="app/another.py", message="Cyclic import (app.b -> app.c -> app.a)"
        )
        self.assertEqual(compare([moved], policy)["status"], "PASS")
        changed = dict(moved, message="Cyclic import (app.a -> app.c -> app.b)")
        self.assertEqual(compare([changed], policy)["status"], "FAIL")
        self.assertEqual(compare([moved, moved], policy)["status"], "FAIL")
        self.assertEqual(compare([dict(moved, type="error")], policy)["status"], "FAIL")
