"""Exercise advisory approval boundaries and public evidence redaction."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from audit_installed_dependencies import audit_locked_local_build
from engineering_workspace import EngineeringWorkspace
from sanitize_ci_evidence import sanitize
from security_gates import decision_digest, evaluate, findings, identity


class SecurityGateTests(unittest.TestCase):
    """New fixes, severities and production scope invalidate engineering decisions."""

    def test_unverified_cpu_wheel_cannot_use_public_release_audit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "reports/ci"
            folder.mkdir(parents=True)
            provenance = folder / "installation.json"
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
                        "torch",
                        "2.15.0+cpu",
                        provenance,
                        folder / "output.json",
                        workspace=EngineeringWorkspace(root),
                    )
                with self.assertRaises(ValueError):
                    audit_locked_local_build(
                        "torch",
                        "2.15.0+gpu",
                        provenance,
                        folder / "output.json",
                        workspace=EngineeringWorkspace(root),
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

    def test_nested_json_redaction_preserves_escaping_and_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact = root / "provenance.json"
            artifact.write_text(
                json.dumps(
                    {
                        "description": 'DB_URI = \\"postgres://user:private@localhost/db\\"',
                        "nested": [{"LLM_API_KEY": "synthetic-private-api-value"}],
                        "headers": {
                            "Authorization": "Bearer synthetic-private-header",
                            "X-API-Key": "synthetic-private-query-header",
                            "Set-Cookie": "session=synthetic-private-cookie",
                        },
                        "token_count": 42,
                        "provider_key_supplied": False,
                    }
                ),
                encoding="utf-8",
            )
            sanitize(root)
            value = json.loads(artifact.read_text(encoding="utf-8"))
            self.assertEqual(value["token_count"], 42)
            self.assertIs(value["provider_key_supplied"], False)
            self.assertEqual(value["nested"][0]["LLM_API_KEY"], "[REDACTED]")
            self.assertEqual(set(value["headers"].values()), {"[REDACTED]"})
            self.assertNotIn("user:private", value["description"])

    def test_invalid_json_refuses_artifact_sanitization(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "invalid.json").write_text('{"broken":', encoding="utf-8")
            with self.assertRaises(json.JSONDecodeError):
                sanitize(root)

    def test_private_environment_credentials_are_removed_from_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            private = root / "generated.env"
            private.write_text("QDRANT_QUERY_KEY=synthetic-private-query-key\n", encoding="utf-8")
            log = root / "failure.log"
            log.write_text("value=synthetic-private-query-key", encoding="utf-8")
            sanitize(root)
            self.assertFalse(private.exists())
            self.assertNotIn("synthetic-private-query-key", log.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
