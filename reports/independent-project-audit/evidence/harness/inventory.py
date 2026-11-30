"""Generate the audit coverage manifest (CSV + summary JSON) for every tracked file."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()

files = subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines()
untracked = subprocess.check_output(
    ["git", "ls-files", "--others", "--exclude-standard"], cwd=ROOT, text=True
).splitlines()


def category(p: str) -> str:
    if p.startswith("backend/app/evaluation/"):
        return "backend-ai-evaluation"
    for prefix, cat in (
        ("backend/app/llm/", "backend-ai-llm"),
        ("backend/app/rag/", "backend-ai-rag"),
        ("backend/app/orchestration/", "backend-ai-orchestration"),
        ("backend/app/mcp/", "backend-ai-mcp"),
        ("backend/app/api/", "backend-api"),
        ("backend/app/services/", "backend-services"),
        ("backend/app/repositories/", "backend-repositories"),
        ("backend/app/models/", "backend-models"),
        ("backend/app/schemas/", "backend-schemas"),
        ("backend/app/", "backend-core"),
        ("backend/alembic/", "backend-migrations"),
        ("backend/tests/", "backend-tests"),
        ("backend/phase12_e2e/", "backend-acceptance-harness"),
        ("backend/workflow_recovery_tests/", "backend-acceptance-harness"),
        ("backend/data/knowledge/", "ai-corpus"),
        ("backend/data/evaluation/", "ai-eval-data"),
        ("backend/", "backend-config"),
        ("frontend/tests/", "frontend-tests"),
        ("frontend/app/api/", "frontend-bff-routes"),
        ("frontend/app/", "frontend-pages"),
        ("frontend/components/", "frontend-components"),
        ("frontend/lib/", "frontend-lib"),
        ("frontend/", "frontend-config"),
        (".github/", "ci-cd"),
        ("scripts/", "devops-scripts"),
        ("docs/", "documentation"),
        ("reports/", "prior-reports-evidence"),
    ):
        if p.startswith(prefix):
            return cat
    if p.endswith((".md", ".pdf", ".docx")):
        return "documentation"
    return "root-config"


REVIEW = {
    "backend-api": "subagent:backend-core + auditor spot-check",
    "backend-services": "subagent:backend-core / subagent:ai-rag (AI services) + auditor spot-check",
    "backend-repositories": "subagent:backend-core",
    "backend-models": "subagent:backend-core",
    "backend-schemas": "subagent:backend-core",
    "backend-core": "subagent:backend-core + auditor (config, traffic, health, main)",
    "backend-migrations": "subagent:backend-core (models-vs-migrations) + executed via alembic",
    "backend-ai-llm": "subagent:ai-rag + auditor (client.py, structured.py diff)",
    "backend-ai-rag": "subagent:ai-rag + executed live",
    "backend-ai-orchestration": "subagent:ai-rag + executed live",
    "backend-ai-mcp": "subagent:ai-rag",
    "backend-ai-evaluation": "subagent:ai-rag (structure skim; gates/metrics/runner read)",
    "backend-tests": "executed (offline + legacy-DB harness); assertion quality sampled",
    "backend-acceptance-harness": "executed (4 suites) + auditor read of provisioning code",
    "ai-corpus": "subagent:ai-rag + ingested live",
    "ai-eval-data": "subagent:ai-rag (summarized)",
    "backend-config": "auditor (pyproject, Dockerfiles, entrypoint, constraints)",
    "frontend-pages": "subagent:frontend + executed in browser",
    "frontend-bff-routes": "subagent:frontend (contract check vs backend)",
    "frontend-components": "subagent:frontend",
    "frontend-lib": "subagent:frontend",
    "frontend-config": "subagent:frontend + auditor (next.config, proxy.ts, Dockerfile)",
    "frontend-tests": "executed (213 tests) + subagent assertion review",
    "ci-cd": "auditor (ci.yml, release workflows, backend-setup action)",
    "devops-scripts": "inventoried; ci-referenced scripts skimmed (not line-by-line)",
    "documentation": "inventoried; key docs read (README, RELEASE_SCOPE, PRGD extract, Stage 2 final verification); claims treated as hypotheses",
    "prior-reports-evidence": "inventoried only (prior agent evidence; not re-verified line-by-line)",
    "root-config": "auditor",
}

rows = []
for p in files:
    path = ROOT / p
    try:
        data = path.read_bytes()
        binary = b"\0" in data[:4096]
        loc = 0 if binary else data.count(b"\n")
        size = len(data)
    except OSError:
        binary, loc, size = True, 0, 0
    cat = category(p)
    rows.append({"path": p, "category": cat, "bytes": size, "lines": loc, "binary": binary,
                 "tracked": True, "review_depth": REVIEW.get(cat, "inventoried")})
for p in untracked:
    path = ROOT / p
    size = path.stat().st_size if path.exists() else 0
    rows.append({"path": p, "category": "untracked-working-tree", "bytes": size, "lines": "",
                 "binary": "", "tracked": False,
                 "review_depth": "inventoried; code files reviewed via git diff"})

OUT.mkdir(parents=True, exist_ok=True)
with (OUT / "audit_coverage_manifest.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
summary: dict[str, dict[str, int]] = defaultdict(lambda: {"files": 0, "lines": 0, "bytes": 0})
for r in rows:
    s = summary[r["category"]]
    s["files"] += 1
    s["lines"] += r["lines"] or 0
    s["bytes"] += r["bytes"]
(OUT / "audit_coverage_summary.json").write_text(json.dumps(
    {"tracked_files": len(files), "untracked_files": len(untracked),
     "by_category": dict(sorted(summary.items()))}, indent=2))
for k, v in sorted(summary.items()):
    print(f"{k:32s} files={v['files']:5d} lines={v['lines']:7d}")
print("tracked", len(files), "untracked(non-ignored)", len(untracked))
