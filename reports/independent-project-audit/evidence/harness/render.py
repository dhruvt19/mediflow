"""Render structured audit data to Markdown + JSON + CSV."""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_data import COMPONENTS, F, I, T, WEIGHTS  # noqa: E402

OUT = Path(sys.argv[1])
MR = OUT / "machine-readable"
MR.mkdir(parents=True, exist_ok=True)
CONF = {"RC": "Runtime-confirmed", "CC": "Confirmed by code reading", "S": "Suspected"}
sev_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
I.sort(key=lambda x: (sev_order[x["severity"]], x["id"]))


def esc(s: object) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


# ---------- machine-readable ----------
(MR / "issue_register.json").write_text(json.dumps(I, indent=2, ensure_ascii=False), encoding="utf-8")
with (MR / "issue_register.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    keys = list(I[0])
    w.writerow(keys)
    for x in I:
        w.writerow(["; ".join(v) if isinstance(v, list) else v for v in (x[k] for k in keys)])
(MR / "feature_traceability_matrix.json").write_text(json.dumps(F, indent=2, ensure_ascii=False), encoding="utf-8")
with (MR / "feature_traceability_matrix.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    keys = list(F[0])
    w.writerow(keys)
    for x in F:
        w.writerow(["; ".join(v) if isinstance(v, list) else v for v in (x[k] for k in keys)])
overall = {d: round(sum(wt * vals[i] for _, wt, *vals, _j in [(c, wt, Iv, Ev, Pv, j) for c, wt, Iv, Ev, Pv, j in WEIGHTS]) / 100, 1)
           for i, d in enumerate(("implementation", "verified", "production"))}
score = {"method": "Weighted category scores (0-100) per dimension I/E/P; weights from the audit brief; FR-004 weighted x2 and FR-003 x1.5 inside Core.",
         "weights": [dict(category=c, weight_pct=w, I=Iv, E=Ev, P=Pv, justification=j) for c, w, Iv, Ev, Pv, j in WEIGHTS],
         "overall": overall,
         "ranges": {"implementation": [78, 82], "verified": [60, 67], "production": [34, 42]},
         "components": [dict(component=c, implementation=i, verified=e, production=p, status=s, major_issues=m) for c, i, e, p, s, m in COMPONENTS],
         "confidence": "Medium"}
(MR / "production_readiness_scorecard.json").write_text(json.dumps(score, indent=2, ensure_ascii=False), encoding="utf-8")
with (MR / "production_readiness_scorecard.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["component", "implementation_pct", "verified_pct", "production_pct", "status", "major_issues"])
    w.writerows(COMPONENTS)
(MR / "remediation_roadmap.json").write_text(json.dumps(T, indent=2, ensure_ascii=False), encoding="utf-8")

# ---------- 15 issue register ----------
cnt = Counter(x["severity"] for x in I)
conf = Counter(x["confidence"] for x in I)
typ = Counter(x["type"] for x in I)
L = ["# 15 — Complete Issue Register", "",
     "Generated from the single structured source (`machine-readable/issue_register.json` / `.csv`). Duplicate symptoms are merged under one root cause; original reviewer IDs (BE-xx, AI-xx, FE-xx in `working-notes/`) are listed in *Source refs*.", "",
     f"**Totals:** {len(I)} issues — P0 {cnt['P0']}, P1 {cnt['P1']}, P2 {cnt['P2']}, P3 {cnt['P3']}.  ",
     f"**Confidence:** runtime-confirmed {conf['RC']}, confirmed by code reading {conf['CC']}, suspected {conf['S']}.  ",
     f"**Type:** " + ", ".join(f"{k} {v}" for k, v in sorted(typ.items())) + ".", "",
     "Severity: P0 critical blocker · P1 high · P2 medium · P3 low. *Effort* is engineering hours for the fix including tests, excluding review/clinical sign-off.", "",
     "## Summary table", "", "| ID | Sev | Conf | Type | Title | Component | Effort (h) |", "|---|---|---|---|---|---|---|"]
for x in I:
    L.append(f"| [{x['id']}](#{x['id'].lower()}) | {x['severity']} | {x['confidence']} | {x['type']} | {esc(x['title'])} | {esc(x['component'])} | {x['effort_hours']} |")
L += ["", f"Total estimated remediation effort for listed issues: **{sum(x['effort_hours'] for x in I)} h** (≈{sum(x['effort_hours'] for x in I)/8:.0f} person-days), of which the platform item AUD-038 is 240 h.", ""]
for x in I:
    L += [f"## {x['id']}", "", f"### {x['title']}", "",
          f"- **Severity:** {x['severity']} · **Confidence:** {CONF[x['confidence']]} · **Type:** {x['type']} · **Component:** {x['component']}",
          f"- **Affected files:** " + "; ".join(f"`{p}`" for p in x["files"]),
          f"- **Current behaviour:** {x['current_behavior']}",
          f"- **Expected behaviour:** {x['expected_behavior']}",
          f"- **Root cause:** {x['root_cause']}",
          f"- **Reproduction:** {x['reproduction']}",
          f"- **Evidence:** " + "; ".join(f"`{e}`" for e in x["evidence"]),
          f"- **Impact:** {x['impact']}",
          f"- **Recommended fix:** {x['recommended_fix']}",
          f"- **Dependencies:** {x['dependencies'] or '—'}",
          f"- **Estimated effort:** {x['effort_hours']} h",
          f"- **Acceptance criteria:** {x['acceptance_criteria']}",
          f"- **Required regression tests:** {x['regression_tests']}",
          f"- **Source refs:** {', '.join(x['source_refs'])}", ""]
(OUT / "15_COMPLETE_ISSUE_REGISTER.md").write_text("\n".join(L), encoding="utf-8")

# ---------- 08 traceability ----------
L = ["# 08 — Feature Traceability Matrix", "",
     "Requirement IDs: FR/NFR from PRGD v2.0 (`docs/stage-0/PRGD_EXTRACT.md`); EXT = shipped extensions. Lifecycle tested: user action → frontend → BFF → API → service → AI/DB → response → rendering. Percentages: I = implementation, E = verified end-to-end in this audit, P = production readiness. Machine-readable: `machine-readable/feature_traceability_matrix.{json,csv}`.", "",
     "## Functional requirements (detailed)", ""]
for x in [f for f in F if f["requirement_id"].startswith("FR")]:
    L += [f"### {x['requirement_id']} — {x['feature']}", "",
          f"| Field | Value |", "|---|---|",
          f"| Expected | {esc(x['expected'])} |", f"| Actual | {esc(x['actual'])} |",
          f"| Frontend | {esc(x['frontend_files'])} |", f"| Backend | {esc(x['backend_files'])} |",
          f"| Endpoints | {esc(x['endpoints'])} |", f"| Database | {esc(x['database'])} |",
          f"| AI dependencies | {esc(x['ai_dependencies'])} |", f"| Test method | {esc(x['test_method'])} |",
          f"| Result | {esc(x['test_result'])} |", f"| **Status** | **{x['status']}** |",
          f"| I / E / P | {x['implementation_pct']} / {x['verified_pct']} / {x['production_pct']} |",
          f"| Related issues | {', '.join(x['related_issues']) or '—'} |", ""]
L += ["## Extensions", "", "| ID | Feature | Observed | Status | I | E | P | Issues |", "|---|---|---|---|---|---|---|---|"]
for x in [f for f in F if f["requirement_id"].startswith("EXT")]:
    L.append(f"| {x['requirement_id']} | {esc(x['feature'])} | {esc(x['actual'])} | {x['status']} | {x['implementation_pct']} | {x['verified_pct']} | {x['production_pct']} | {', '.join(x['related_issues']) or '—'} |")
L += ["", "## Non-functional requirements", "", "| ID | Requirement | Observed | Status | I | E | P |", "|---|---|---|---|---|---|---|"]
for x in [f for f in F if f["requirement_id"].startswith("NFR")]:
    L.append(f"| {x['requirement_id']} | {esc(x['feature'])} | {esc(x['actual'])} | {x['status']} | {x['implementation_pct']} | {x['verified_pct']} | {x['production_pct']} |")
st = Counter(x["status"] for x in F)
L += ["", "## Status distribution", "", "| Status | Count |", "|---|---|"] + [f"| {k} | {v} |" for k, v in st.most_common()]
(OUT / "08_FEATURE_TRACEABILITY_MATRIX.md").write_text("\n".join(L) + "\n", encoding="utf-8")

# ---------- 14 scorecard ----------
L = ["# 14 — Production Readiness Scorecard", "",
     "## Method", "",
     "Three independent dimensions per category, each 0–100: **I** implementation completeness (required behaviour exists in code), **E** end-to-end functional verification (demonstrated in this audit by execution; unverified behaviour receives no E credit), **P** production readiness (security, reliability, operability, scalability and governance criteria for real deployment). Category weights follow the audit brief; no category was excluded (billing is out of PRGD scope and is therefore *not* credited to Core). Inside Core, FR-004 (documentation) is weighted ×2 and FR-003 (RAG) ×1.5 because they are the product's core value; all other FRs ×1. Scores are judgements anchored to the evidence in reports 03–13; given sample sizes, read them as ±3–5 points.", "",
     "## Weighted overall", "", "| Category | Weight | I | E | P | Basis |", "|---|---|---|---|---|---|"]
for c, wt, Iv, Ev, Pv, j in WEIGHTS:
    L.append(f"| {c} | {wt}% | {Iv} | {Ev} | {Pv} | {esc(j)} |")
L += [f"| **Weighted total** | 100% | **{overall['implementation']}** | **{overall['verified']}** | **{overall['production']}** | |", "",
      "Core sub-scores (FR-001…FR-008, weights 1,1,1.5,2,1,1,1,1): I 81.3, E 61.8, P 39.5 — see `08_FEATURE_TRACEABILITY_MATRIX.md`.", "",
      "| Headline | Value |", "|---|---|",
      f"| Overall implementation completion | **≈{overall['implementation']:.0f}%** (range 78–82) |",
      f"| Remaining implementation | **≈{100 - overall['implementation']:.0f}%** |",
      f"| Verified functional completion | **≈{overall['verified']:.0f}%** (range 60–67) |",
      "| Core feature completion (I / E) | **81% / 62%** |",
      f"| Production readiness | **≈{overall['production']:.0f}%** (range 34–42) |",
      "| Assessment confidence | **Medium** |", "",
      "## Component scorecard", "", "| Component | Implementation % | Verified % | Production % | Status | Major issues |", "|---|---|---|---|---|---|"]
for c, i_, e_, p_, s, m in COMPONENTS:
    L.append(f"| {c} | {i_} | {e_} | {p_} | {s} | {esc(m)} |")
L += ["", "## Comparison with prior (Codex) estimate", "",
      "The prior historical estimate in `RELEASE_SCOPE.md` / Stage 2 report was 79.75% I / 66.5% E / 42.75% P (explicitly not recomputed after Stage 2). This independent computation lands close on implementation (≈80) but lower on verification and readiness, mainly because live execution showed the AI documentation output is not fit for purpose (AUD-001/002) and the provider-lease lockout (AUD-004) — neither is visible in the provider-free CI evidence.", "",
      "## Unverified scope and limitations", "",
      "- LLM behaviour sampled with 31 provider attempts on one model (`openai/gpt-oss-120b` via Groq) — small n; prompt-injection resistance n=1.",
      "- Docker production images were not rebuilt or rescanned in this audit (prior hosted evidence cited). `pip-audit` not re-run.",
      "- Execution host was Windows 11 with Python 3.12.2 / Node 22.19 / torch 2.14 (canonical: Linux, 3.12.16, 22.23.5, torch 2.15).",
      "- Medication and counselling modules verified only by the legacy DB test suite, not live.",
      "- Clinical validity of any AI output is **not assessed** (requires qualified clinical reviewers).",
      "- No production or staging environment exists to verify NFR-003/005/006/010-014; these score near zero by design, not by test failure.", ""]
(OUT / "14_PRODUCTION_READINESS_SCORECARD.md").write_text("\n".join(L), encoding="utf-8")

# ---------- 16 roadmap ----------
stage_names = {0: "Baseline preservation", 1: "Critical blockers", 2: "Core functional completion", 3: "AI & RAG completion",
               4: "Database & infrastructure", 5: "Engineering quality", 6: "Testing & security", 7: "Production hardening", 8: "Final release validation"}
L = ["# 16 — Pending Work and Remediation Roadmap", "",
     "Dependency-aware stages. Effort in person-days for one senior full-stack/ML engineer familiar with the codebase. Every task traces to issues in `15_COMPLETE_ISSUE_REGISTER.md`. Machine-readable: `machine-readable/remediation_roadmap.json`.", ""]
tot = 0
for s in range(9):
    ts = [t for t in T if t["stage"] == s]
    if not ts:
        continue
    days = sum(t["effort_person_days"] for t in ts)
    tot += days
    L += [f"## Stage {s} — {stage_names[s]}  ({days:g} person-days)", "", "| Task | Pri | Description | Issues | Prerequisites | Effort (d) |", "|---|---|---|---|---|---|"]
    for t in ts:
        L.append(f"| {t['task_id']} | {t['priority']} | {esc(t['description'])} | {', '.join(t['related_issues'])} | {esc(t['prerequisites'])} | {t['effort_person_days']:g} |")
    L.append("")
    for t in ts:
        L += [f"### {t['task_id']} — {t['description']}", "",
              f"- **Priority:** {t['priority']} · **Related findings:** {', '.join(t['related_issues'])}",
              f"- **Affected files:** " + "; ".join(f"`{p}`" for p in t["files"]),
              f"- **Prerequisites:** {t['prerequisites']}",
              f"- **Implementation approach:** {t['approach']}",
              f"- **Expected outcome:** {t['expected_outcome']}",
              f"- **Estimated effort:** {t['effort_person_days']:g} person-days",
              f"- **Acceptance criteria:** {t['acceptance_criteria']}",
              f"- **Required tests:** {t['required_tests']}", ""]
L += ["## Totals and uncertainty", "",
      f"- **Pending tasks:** {len(T)} (covering all {len(I)} issues).",
      f"- **Estimated engineering effort:** **≈{tot:g} person-days** (≈{tot/20:.1f} person-months), range **{tot*0.8:.0f}–{tot*1.4:.0f}** days.",
      "- Critical path: T-00.2 → T-01.1 → T-03.1 → T-02.1/T-02.2 → T-06.2 → T-07.* → T-08.1.",
      "- Highest uncertainty: Stage 7 (cloud platform, SSO/MFA, compliance controls) and model-quality iteration in T-01.1/T-02.1/T-03.1 (depends on provider behaviour).",
      "- Excluded: clinical validation/UAT by qualified reviewers, legal/privacy assessment (HIPAA/GDPR/DPDP), provider BAA/DPA procurement.", ""]
(OUT / "16_PENDING_WORK_AND_REMEDIATION_ROADMAP.md").write_text("\n".join(L), encoding="utf-8")
print("issues", len(I), dict(cnt), "features", len(F), "tasks", len(T), "days", tot, "overall", overall, "hours", sum(x['effort_hours'] for x in I))
