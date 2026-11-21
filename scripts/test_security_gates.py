"""Exercise advisory approval boundaries and public evidence redaction."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from audit_installed_dependencies import audit_locked_local_build
from sanitize_ci_evidence import sanitize
from security_gates import decision_digest, evaluate, findings, identity


class SecurityGateTests(unittest.TestCase):
    """New fixes, severities and production scope invalidate engineering decisions."""

    def test_unverified_cpu_wheel_cannot_use_public_release_audit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            provenance = root / "installation.json"
            provenance.write_text(
                json.dumps(
                    {
                        "install": [
                            {
                                "metadata": {"name": "torch", "version": "2.15.0+cpu"},
                                "download_info": {
                                    "url": "https://untrusted.invalid/torch.whl",
                                    "archive_info": {"hashes": {"sha256": "0" * 64}},
                                },
                            }
                        ]
                    }
                )
            )
            with patch(
                "audit_installed_dependencies.subprocess.run",
                side_effect=AssertionError("Unexpected advisory call"),
            ):
                with self.assertRaises(ValueError):
                    audit_locked_local_build(
                        "torch", "2.15.0+cpu", provenance, "unused", root / "output.json"
                    )
                with self.assertRaises(ValueError):
                    audit_locked_local_build(
                        "torch", "2.15.0+gpu", provenance, "unused", root / "output.json"
                    )

    def test_advisory_decision_is_exact_expiring_and_scope_bound(self) -> None:
        report = {
            "SchemaVersion": 2,
            "ArtifactType": "container_image",
            "Metadata": {"ImageID": "sha256:" + "a" * 64, "OS": {"Family": "debian"}},
            "Results": [
                {
                    "Class": "os-pkgs",
                    "Type": "debian",
                    "Vulnerabilities": [
                        {
                            "VulnerabilityID": "CVE-2099-0001",
                            "PkgName": "sample",
                            "InstalledVersion": "1",
                            "Severity": "LOW",
                        }
                    ],
                },
                {"Class": "lang-pkgs", "Type": "python-pkg"},
            ],
        }
        decisions = {
            "approval": {
                "actual_response": "Approve",
                "owner": "test-owner",
                "scopes": ["engineering"],
                "expires": "2099-01-01",
            },
            "exceptions": [
                {
                    "profile": "backend",
                    "identity": identity(findings(report)[0]),
                    "reason": "Synthetic test",
                    "owner": "test-owner",
                    "reassess_when": "Fix published",
                }
            ],
        }
        decisions["approval"]["exceptions_sha256"] = decision_digest(decisions["exceptions"])
        self.assertEqual(evaluate(report, decisions, "backend", "engineering")["status"], "PASS")
        decisions["exceptions"].append(dict(decisions["exceptions"][0]))
        self.assertEqual(evaluate(report, decisions, "backend", "engineering")["status"], "FAIL")
        decisions["exceptions"].pop()
        self.assertEqual(evaluate(report, decisions, "backend", "production")["status"], "FAIL")
        vulnerability = report["Results"][0]["Vulnerabilities"][0]
        vulnerability["FixedVersion"] = "2"
        self.assertEqual(evaluate(report, decisions, "backend", "engineering")["status"], "FAIL")

        vulnerability.pop("FixedVersion")
        vulnerability["Severity"] = "HIGH"
        self.assertEqual(evaluate(report, decisions, "backend", "engineering")["status"], "FAIL")
        vulnerability["Severity"] = "LOW"
        decisions["approval"]["expires"] = "2000-01-01"
        self.assertEqual(evaluate(report, decisions, "backend", "engineering")["status"], "FAIL")

    def test_empty_or_wrong_artifact_scan_cannot_pass(self) -> None:
        with self.assertRaises(ValueError):
            evaluate({"SchemaVersion": 2, "Results": []}, {}, "backend", "engineering")

    def test_receipts_and_credential_values_are_not_published(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "receipt.json").write_text('{"password":"synthetic-private-value"}')
            log = root / "test.log"
            log.write_text("synthetic-private-value postgresql://user:private@localhost/db")
            sanitize(root)
            self.assertFalse((root / "receipt.json").exists())
            self.assertNotIn("synthetic-private-value", log.read_text())
            self.assertNotIn("user:private", log.read_text())


if __name__ == "__main__":
    unittest.main()
