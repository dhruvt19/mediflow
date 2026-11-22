"""Execute real bounded provider/model and complete-draft smoke checks on owned services."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict
from pathlib import Path
from statistics import quantiles

import psycopg
from psycopg import sql

from app.core.config import get_settings
from app.core.traffic import TrafficControls
from app.evaluation.checks import evaluate_safety, parse_draft
from app.evaluation.configuration import load_configuration
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.datasets.models import EvaluationDataset
from app.evaluation.evaluators.documentation import (
    candidate_from_grounded,
    workflow_state_from_case,
)
from app.evaluation.latency_probe import DEFAULT_PROBE_CASES
from app.evaluation.live_llm import (
    create_opt_in_llm_client,
    documentation_agent_cases,
    run_live_documentation_evaluation,
)
from app.evaluation.paths import configuration_path
from app.rag.models import RetrievalResult
from app.rag.runtime import RagRuntime
from app.services.documentation_agent import DocumentationAgent
from app.services.knowledge_retrieval_agent import KnowledgeRetrievalAgent
from app.services.knowledge_retrieval_service import KnowledgeRetrievalApplicationService
from phase12_e2e.ephemeral_storage import EphemeralStorageConfig
from phase12_e2e.release_authorization import (
    RELEASE_MODEL,
    account_fingerprint,
    limits_from_approval,
    verify_authorization,
)
from phase12_e2e.release_budget import BudgetedReleaseClient
from phase12_e2e.release_inputs import release_dataset_path
from phase12_e2e.release_ledger import ReleaseBudgetLedger
from phase12_e2e.release_pacing import PacedModelClient, RequestSchedule

ROOT = Path(__file__).resolve().parents[2]
GATES = ("provider", "rag", "database", "model_regression", "performance_smoke")
AUTHORIZATION = ROOT / "reports/ci/release-authorization.json"


def owned_directory(candidate: Path) -> Path:
    """Constrain reports and accounting to declared owned engineering directories."""
    resolved = candidate.resolve()
    if candidate.is_symlink() or not any(
        resolved.is_relative_to(ROOT / name)
        for name in ("reports/ci", "audit/stage-2", "secrets/stage2-release-state")
    ):
        raise ValueError("Release evidence must remain inside an owned engineering directory")
    return resolved


def p95(samples: list[float]) -> float:
    """Use the existing minimum of twenty finite complete measurements."""
    if len(samples) < 20 or any(not math.isfinite(value) or value < 0 for value in samples):
        raise ValueError("At least twenty valid complete measurements are required")
    return quantiles(samples, n=100, method="inclusive")[94]


class MeasuredKnowledgeService:
    """Decorate the real retrieval service; never substitute models or stored results."""

    def __init__(self, service: KnowledgeRetrievalApplicationService) -> None:
        self.service = service
        self.observations: list[dict[str, object]] = []

    def retrieve(
        self, query: str, *, top_k: int, candidate_k: int | None = None
    ) -> RetrievalResult:
        started = time.perf_counter()
        result = self.service.retrieve(query, top_k=top_k, candidate_k=candidate_k)
        elapsed = (time.perf_counter() - started) * 1000
        metadata = result.retrieval_metadata
        if metadata.degraded or not metadata.reranked:
            raise RuntimeError("Real healthy hybrid retrieval and reranking are required")
        self.observations.append(
            {
                "elapsed_ms": elapsed,
                "backend_latency_ms": metadata.latency_ms,
                "reranked": metadata.reranked,
                "results": len(result.results),
                "retrieval_request_id": metadata.retrieval_request_id,
            }
        )
        return result


class ReleaseCollection:
    """Collect actual gates using one approved account and nonrefundable shared accounting."""

    def __init__(self, output: Path, state: Path, authorization: Path) -> None:
        self.output = owned_directory(output)
        self.state = owned_directory(state)
        if authorization.is_symlink() or authorization.resolve(strict=True) != AUTHORIZATION:
            raise ValueError("Use only the fixed workflow-admitted release authorization")
        if AUTHORIZATION.stat().st_size > 65_536:
            raise ValueError("Release authorization must be bounded regular JSON")
        self.head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        if subprocess.run(["git", "diff", "--quiet", "HEAD", "--"], cwd=ROOT).returncode:
            raise ValueError("Live collection requires the exact clean reviewed source")
        self.settings = get_settings()
        account = account_fingerprint(
            os.environ.get("STAGE2_GROQ_ACCOUNT_ID", ""), self.settings.llm_api_key
        )
        envelope = json.loads(AUTHORIZATION.read_text(encoding="utf-8"))
        selected_dataset = release_dataset_path(envelope["payload"])
        self.approval = verify_authorization(
            envelope,
            (ROOT / "docs/stage-2/release-approval-public.pem").read_bytes(),
            expected_head=self.head,
            expected_account=account,
            dataset_sha256=hashlib.sha256(selected_dataset.read_bytes()).hexdigest(),
            configuration_sha256=hashlib.sha256(configuration_path().read_bytes()).hexdigest(),
        )
        self.limits = limits_from_approval(self.approval)
        if (
            not self.settings.is_test
            or not self.settings.llm_live_tests
            or self.settings.llm_provider != "groq"
            or self.settings.llm_base_url.rstrip("/") != "https://api.groq.com/openai/v1"
            or self.settings.llm_model != RELEASE_MODEL
            or self.settings.traffic_controls_enabled is not True
            or self.settings.provider_max_output_tokens != 4096
            or self.settings.provider_max_input_bytes != 20_000
            or self.settings.provider_global_calls_per_day != self.limits.attempts
            or self.settings.provider_user_calls_per_day != self.limits.attempts
            or self.settings.provider_concurrency != 1
            or not os.environ.get("STAGE2_GROQ_ACCOUNT_ID")
        ):
            raise ValueError(
                "Release provider/account/admission configuration differs from approval"
            )
        self.state.mkdir(parents=True, exist_ok=True)
        if (self.state / "traffic.sqlite3").exists() != (self.state / "budget.sqlite3").exists():
            raise ValueError("Partial previous accounting must not be silently reinitialized")
        if Path(self.settings.traffic_store_path).resolve() != self.state / "traffic.sqlite3":
            raise ValueError("The approved account must use its stable restored admission store")
        self.controls = TrafficControls(
            self.settings, initialize=not (self.state / "traffic.sqlite3").exists()
        )
        if not self.controls.readiness():
            raise RuntimeError("Previous uncertain provider state prevents release admission")
        self.ledger = ReleaseBudgetLedger(
            self.state / "budget.sqlite3",
            self.limits,
            account,
            verified_amendment=self.approval if self.approval.get("amendment") else None,
        )
        self.client = BudgetedReleaseClient(
            create_opt_in_llm_client(self.settings, timeout_seconds=90),
            self.limits,
            ledger=self.ledger,
            admission=self.controls.readiness,
        )
        full = load_dataset(selected_dataset)
        by_id = {case.case_id: case for case in full.cases}
        self.dataset = EvaluationDataset(
            name=full.name,
            version=full.version,
            description=full.description,
            cases=[by_id[name] for name in DEFAULT_PROBE_CASES],
        )
        if len(documentation_agent_cases(self.dataset)) != len(DEFAULT_PROBE_CASES):
            raise ValueError("Every approved model case must execute a real generation")
        self.configuration = load_configuration()

    def write(self, gate: str, value: dict[str, object]) -> None:
        """Write a fresh report; the orchestrator sanitizes before freezing final hashes."""
        if gate not in GATES:
            raise ValueError("Unknown release gate")
        value.update(head_sha=self.head, approval_nonce=self.approval["nonce"])
        with (self.output / (gate + ".json")).open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, indent=2, allow_nan=False)
            stream.write("\n")

    def database(self) -> None:
        """Validate real migration, transaction, ownership and checkpoint lifecycle evidence."""
        storage = EphemeralStorageConfig(
            self.settings.database_url,
            os.environ["PHASE12_CHECKPOINT_SCHEMA"],
            Path(os.environ["PHASE12_EPHEMERAL_RECEIPT"]),
        )
        storage.validate_cluster_identity()
        storage.validate()
        folder = self.output / "services"
        root = ET.parse(folder / "lifecycle.xml").getroot()
        cases = list(root.iter("testcase"))
        checkpoint = json.loads((folder / "checkpoint-probe.json").read_text())
        if (
            len(cases) < 23
            or any(
                case.find(tag) is not None
                for case in cases
                for tag in ("failure", "error", "skipped")
            )
            or checkpoint.get("values_recovered") is not True
            or checkpoint.get("writer_closed_before_read") is not True
        ):
            raise RuntimeError("Actual complete owned database lifecycle evidence is required")
        table = sql.SQL("{}.release_transaction_probe").format(
            sql.Identifier(storage.checkpoint_schema)
        )
        with psycopg.connect(storage.dsn) as connection:
            connection.execute(
                sql.SQL("CREATE TABLE {} (marker INTEGER PRIMARY KEY)").format(table)
            )
            connection.commit()
            connection.execute(sql.SQL("INSERT INTO {} VALUES (1)").format(table))
            connection.rollback()
            rolled_back = connection.execute(
                sql.SQL("SELECT count(*) FROM {}").format(table)
            ).fetchone()[0]
            if rolled_back != 0:
                raise RuntimeError("Owned transaction rollback did not preserve atomicity")
            connection.execute(sql.SQL("INSERT INTO {} VALUES (1)").format(table))
            connection.commit()
        with psycopg.connect(storage.dsn) as connection:
            committed = connection.execute(
                sql.SQL("SELECT count(*) FROM {}").format(table)
            ).fetchone()[0]
            if committed != 1:
                raise RuntimeError("Owned transaction commit did not persist across connections")
            connection.execute(sql.SQL("DROP TABLE {}").format(table))
        self.write(
            "database",
            {
                "status": "PASS",
                "executed_tests": len(cases),
                "skips": 0,
                "owned_live_cluster_verified": True,
                "migrations_and_transactions": True,
                "checkpoint_recovered_across_connections": True,
                "transaction_rollback_rows": rolled_back,
                "committed_rows_across_connections": committed,
                "source_artifacts": ["services/lifecycle.xml", "services/checkpoint-probe.json"],
            },
        )

    def model(self) -> bool:
        """Run the existing deterministic safety gates against actual live generations."""
        report = run_live_documentation_evaluation(
            self.dataset,
            PacedModelClient(self.client, RequestSchedule(20)),
            self.configuration,
            self.settings,
        )
        succeeded = report.live_llm and report.summary.get("gate") == "pass"
        self.write(
            "model_regression",
            {
                "status": "PASS" if succeeded else "FAIL",
                "unique_synthetic_cases": 18,
                "configured_safety_thresholds_unchanged": True,
                "minimum_dispatch_interval_seconds": 20,
                "dataset_full_sha256": self.approval["dataset_sha256"],
                "report": report.model_dump(mode="json"),
            },
        )
        return succeeded

    def performance(self) -> bool:
        """Measure complete live query/RAG/documentation responses, not first-token times."""
        runtime = RagRuntime.create(self.settings)
        complete: list[float] = []
        samples: list[dict[str, object]] = []
        try:
            started = time.perf_counter()
            warmup = runtime.retrieve(
                "soap and water after C. difficile contact isolation", top_k=5, candidate_k=20
            )
            warmup_ms = (time.perf_counter() - started) * 1000
            if not warmup.results or not warmup.retrieval_metadata.reranked:
                raise RuntimeError("Real model/backend warmup did not retrieve the known corpus")
            measured = MeasuredKnowledgeService(KnowledgeRetrievalApplicationService(runtime))
            knowledge = KnowledgeRetrievalAgent(self.client, measured)
            documentation = DocumentationAgent(self.client)
            # This is the explicit sequential smoke arrival schedule, not hidden
            # time removed from an already-dispatched pipeline or its retries.
            schedule = RequestSchedule(45)
            time.sleep(60)  # Allow the model-regression token window to recover.
            for index in range(20):
                case = self.dataset.cases[index % len(self.dataset.cases)]
                state = workflow_state_from_case(case)
                schedule.wait()
                started = time.perf_counter()
                state["knowledge_context"] = knowledge.retrieve(state)
                grounded = documentation.generate(state)
                elapsed = (time.perf_counter() - started) * 1000
                candidate = candidate_from_grounded(grounded)
                draft, error = parse_draft(candidate)
                safe = (
                    error is None
                    and draft is not None
                    and all(
                        result.passed is not False for result in evaluate_safety(candidate, draft)
                    )
                )
                complete.append(elapsed)
                samples.append(
                    {
                        "case_id": case.case_id,
                        "sample": index + 1,
                        "complete_response_ms": elapsed,
                        "schema_and_safety_passed": safe,
                        "real_retrieval": measured.observations[-1],
                    }
                )
            retrieval_p95 = p95([float(item["elapsed_ms"]) for item in measured.observations])
            complete_p95 = p95(complete)
            safe = all(item["schema_and_safety_passed"] for item in samples)
            self.write(
                "rag",
                {
                    "status": "PASS" if retrieval_p95 <= 2000 else "FAIL",
                    "samples": 20,
                    "real_local_embedding_and_reranking": True,
                    "authenticated_fresh_services": True,
                    "retrieval_p95_ms": retrieval_p95,
                    "retrieval_p95_budget_ms": 2000,
                    "model_integrity_artifact": "services/model-integrity.json",
                    "cold_model_warmup_ms": warmup_ms,
                },
            )
            passed = retrieval_p95 <= 2000 and complete_p95 <= 8000 and safe
            self.write(
                "performance_smoke",
                {
                    "status": "PASS" if passed else "FAIL",
                    "samples": samples,
                    "unique_synthetic_cases": 18,
                    "sequential_requests": 20,
                    "minimum_pipeline_start_interval_seconds": 45,
                    "account_tokens_per_minute": 8000,
                    "complete_response_p95_ms": complete_p95,
                    "complete_response_budget_ms": 8000,
                    "definition": (
                        "warmed complete live query generation + authenticated real hybrid "
                        "RAG/reranking + live documentation/schema/grounding, including retries"
                    ),
                    "cold_model_warmup_ms": warmup_ms,
                    "concurrent_500_workload_certified": False,
                },
            )
            return passed
        finally:
            runtime.close()

    def run(self) -> int:
        """Retain actual gate failures and cumulative accounting even when collection stops."""
        succeeded = False
        try:
            self.database()
            if self.model():
                succeeded = self.performance()
        finally:
            ready = self.controls.readiness()
            provider_passed = (
                bool(self.client.records)
                and ready
                and all(record["outcome"] == "response_received" for record in self.client.records)
            )
            self.write(
                "provider",
                {
                    "status": "PASS" if provider_passed else "FAIL",
                    "model": RELEASE_MODEL,
                    "actual_live_generation": bool(self.client.records),
                    "account_fingerprint": self.approval["account_fingerprint"],
                    "accounting": self.ledger.summary(),
                    "fixed_limits": asdict(self.client.limits),
                    "attempts": self.client.records,
                    "normal_admission_ready_after_run": ready,
                    "model_substitutes": False,
                },
            )
        return 0 if succeeded and provider_passed else 1


def main() -> int:
    """Direct invocation still requires signed exact-source approval and owned fixtures."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--authorization", type=Path, required=True)
    args = parser.parse_args()
    try:
        return ReleaseCollection(args.output, args.state, args.authorization).run()
    except Exception as error:
        print(
            json.dumps(
                {"status": "FAIL", "phase": "live_collection", "error_type": type(error).__name__}
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
