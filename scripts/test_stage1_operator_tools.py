"""Nondestructive vector provisioning must preserve pre-existing collections."""

from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

import stage4_ops


class VectorProvisioningTests(unittest.TestCase):
    """Exercise operator and application separation without contacting services."""

    def test_offline_operator_action_refuses_forwarded_plugins_before_execution(self) -> None:
        with (
            patch.object(
                stage4_ops.sys, "argv", ["stage4_ops", "offline-tests", "-p", "untrusted"]
            ),
            patch.object(
                stage4_ops.subprocess, "run", side_effect=AssertionError("Execution forbidden")
            ),
            self.assertRaises(ValueError),
        ):
            stage4_ops.offline_tests()

    def test_existing_collection_requires_no_mutation(self) -> None:
        requests = Mock(
            side_effect=[
                (200, {"result": {"config": {"params": {"vectors": {"size": 384}}}}}),
                (401, {}),
                (200, {}),
            ]
        )
        with (
            patch.object(
                stage4_ops,
                "values",
                return_value={"QDRANT_ADMIN_KEY": "operator", "QDRANT_QUERY_KEY": "query"},
            ),
            patch.object(stage4_ops, "vector_request", requests),
        ):
            stage4_ops.provision_vector()
        self.assertTrue(all("payload" not in call.kwargs for call in requests.call_args_list))

    def test_missing_collection_is_created_only_by_operator(self) -> None:
        requests = Mock(side_effect=[(404, {}), (200, {}), (401, {}), (200, {})])
        with (
            patch.object(
                stage4_ops,
                "values",
                return_value={"QDRANT_ADMIN_KEY": "operator", "QDRANT_QUERY_KEY": "query"},
            ),
            patch.object(stage4_ops, "vector_request", requests),
        ):
            stage4_ops.provision_vector()
        creation = requests.call_args_list[1]
        self.assertEqual(creation.kwargs["key"], "operator")
        self.assertEqual(creation.kwargs["payload"]["vectors"]["size"], 384)

    def test_mismatched_existing_collection_is_never_replaced(self) -> None:
        requests = Mock(
            return_value=(200, {"result": {"config": {"params": {"vectors": {"size": 768}}}}})
        )
        with (
            patch.object(stage4_ops, "values", return_value={"QDRANT_ADMIN_KEY": "operator"}),
            patch.object(stage4_ops, "vector_request", requests),
            self.assertRaises(RuntimeError),
        ):
            stage4_ops.provision_vector()
        requests.assert_called_once()


if __name__ == "__main__":
    unittest.main()
