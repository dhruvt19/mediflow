"""Offline regression tests for contract metadata; fixtures never grant real approvals."""

from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import verify_stage0_contract as contract


class StageZeroContractTests(unittest.TestCase):
    """Keep artifact acceptance distinct from human/domain authorization."""

    def test_original_score_contract_is_accepted(self) -> None:
        scoring = json.loads((contract.ROOT / "docs/stage-0/scoring-contract.json").read_text())
        self.assertEqual(contract.validate_scoring(scoring), [])

    def test_reweighting_and_denominator_substitution_are_rejected(self) -> None:
        scoring = json.loads((contract.ROOT / "docs/stage-0/scoring-contract.json").read_text())
        for mutation in ("weights", "denominator", "baseline", "credit"):
            with self.subTest(mutation=mutation):
                changed = copy.deepcopy(scoring)
                if mutation == "weights":
                    changed["weights"][0]["weight"] += 1
                elif mutation == "denominator":
                    changed["coverage_counts_are_score_denominators"] = True
                elif mutation == "baseline":
                    changed["baseline_scores"]["implementation"] = 100
                else:
                    changed["new_scores_awarded"] = True
                self.assertTrue(contract.validate_scoring(changed))

    def test_empty_approval_groups_cannot_bypass_gate(self) -> None:
        gate = {
            "contract_version": contract.CONTRACT_VERSION,
            "stage0_status": "PASS",
            "denominators_approved": True,
            "task_status": {},
            "decisions": {},
            "required_signoffs": {},
        }
        blockers = contract.validate_gate(gate)
        self.assertTrue(any("task_status" in item for item in blockers))
        self.assertTrue(any("decisions" in item for item in blockers))
        self.assertTrue(any("sign-off roles" in item for item in blockers))

    def test_current_partial_owner_approval_does_not_pass_full_gate(self) -> None:
        gate = json.loads((contract.ROOT / "docs/stage-0/release-gates.json").read_text())
        gate["required_signoffs"]["Project Owner"]["status"] = "APPROVED_FOR_ENGINEERING_PLAN"
        blockers = contract.validate_gate(gate)
        self.assertTrue(blockers)
        self.assertTrue(any("Project Owner" in item for item in blockers))

    def test_modified_document_cannot_reuse_unchanged_manifest(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mediflow-stage0-manifest-") as directory:
            root = Path(directory)
            document = root / "contract.md"
            document.write_text("Original synthetic fixture.")
            manifest = {
                "contract_version": contract.CONTRACT_VERSION,
                "scope": "FULL_STAGE_0_PERSONAL_PROJECT",
                "files": [
                    {
                        "path": "contract.md",
                        "sha256": hashlib.sha256(document.read_bytes()).hexdigest(),
                    }
                ],
            }
            with (
                patch.object(contract, "ROOT", root),
                patch.object(contract, "NORMATIVE_PATHS", {"contract.md"}),
            ):
                self.assertEqual(contract.validate_manifest(manifest), [])
                document.write_text("Changed fixture, old manifest remains.")
                self.assertTrue(contract.validate_manifest(manifest))

    def test_complete_metadata_is_not_always_rejected_but_stale_evidence_is(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mediflow-stage0-unit-") as directory:
            root = Path(directory)
            manifest = root / "docs/stage-0/contract-manifest.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text('{"fixture": "synthetic metadata, not approval"}')
            (root / "fixture-approval.md").write_text("Synthetic unit fixture only.")
            approval = {
                "status": "APPROVED",
                "scope": "FULL_STAGE_0_PERSONAL_PROJECT",
                "person": "Synthetic unit fixture - not a real signatory",
                "signed_at": "2026-11-19T00:00:00+00:00",
                "evidence": "fixture-approval.md",
                "contract_version": contract.CONTRACT_VERSION,
                "contract_manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
            }
            gate = {
                "contract_version": contract.CONTRACT_VERSION,
                "stage0_status": "PASS",
                "scope": "FULL_STAGE_0_PERSONAL_PROJECT",
                "approval_model": "SOLE_OWNER",
                "production_status": "BLOCKED",
                "patient_data_use": "BLOCKED",
                "denominators_approved": True,
                "task_status": dict.fromkeys(contract.TASK_IDS, "PASS"),
                "decisions": dict.fromkeys(contract.DECISION_IDS, "APPROVED"),
                "required_signoffs": {role: dict(approval) for role in contract.SIGNOFF_ROLES},
            }
            with patch.object(contract, "ROOT", root):
                # Structural validity is not human identity/signature authentication.
                self.assertEqual(contract.validate_gate(gate), [])
                for mutation in ("scope", "version", "manifest", "path"):
                    with self.subTest(mutation=mutation):
                        changed = copy.deepcopy(gate)
                        row = changed["required_signoffs"]["Project Owner"]
                        field, value = {
                            "scope": ("status", "APPROVED_FOR_ENGINEERING_PLAN"),
                            "version": ("contract_version", "S0-RC-1"),
                            "manifest": ("contract_manifest_sha256", "old-content-hash"),
                            "path": ("evidence", "../outside-review.md"),
                        }[mutation]
                        row[field] = value
                        self.assertTrue(contract.validate_gate(changed))

    def test_actual_final_owner_acceptance_passes(self) -> None:
        gate = json.loads((contract.ROOT / "docs/stage-0/release-gates.json").read_text())
        self.assertEqual(contract.validate_gate(gate), [])
        for field in ("production_status", "patient_data_use"):
            with self.subTest(field=field):
                changed = copy.deepcopy(gate)
                changed[field] = "PASS"
                self.assertTrue(contract.validate_gate(changed))

    def test_owner_acceptance_cannot_fabricate_clinical_or_runtime_proof(self) -> None:
        directory = contract.ROOT / "docs/stage-0"
        receipt = json.loads(
            (directory / "approval-evidence/sole-owner-final-approval.json").read_text()
        )
        conditions = json.loads((directory / "production-conditions.json").read_text())
        self.assertEqual(contract.validate_owner_authority(receipt, conditions), [])
        bad_receipt = dict(receipt, clinical_qualification_asserted=True)
        self.assertTrue(contract.validate_owner_authority(bad_receipt, conditions))
        for mutation in ("remove", "waive", "fake_pass"):
            with self.subTest(mutation=mutation):
                changed = copy.deepcopy(conditions)
                if mutation == "remove":
                    changed["conditions"].pop()
                elif mutation == "waive":
                    changed["conditions"][0]["mandatory"] = False
                else:
                    changed["conditions"][0]["status"] = "PASS"
                self.assertTrue(contract.validate_owner_authority(receipt, changed))


if __name__ == "__main__":
    unittest.main()
