"""Phase A live API probe (no LLM key). Writes evidence JSON; never prints secrets."""

from __future__ import annotations

import json
import statistics
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8765/api/v1"
SCRATCH = Path(__file__).resolve().parent
OUT = Path(sys.argv[1])
ACC = json.loads((SCRATCH / "live" / "accounts.json").read_text())
R: dict[str, object] = {}
c = httpx.Client(base_url=BASE, timeout=60)


def rec(name: str, resp: httpx.Response, expect: int | tuple[int, ...] | None = None, **extra):
    body = resp.text[:600]
    ok = None if expect is None else resp.status_code in ((expect,) if isinstance(expect, int) else expect)
    R[name] = {"status": resp.status_code, "expect": expect, "pass": ok, "body": body, **extra}
    print(f"{'PASS' if ok else ('INFO' if ok is None else 'FAIL'):4s} {name}: {resp.status_code}")
    return resp


def H(tok: str, **kw) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}", **kw}


def idem() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def login(email: str, pw: str) -> str:
    r = c.post("/auth/login", data={"username": email, "password": pw})
    r.raise_for_status()
    return r.json()["access_token"]


# ---------------- A1 authentication ----------------
admin = login(ACC["admin"]["email"], ACC["admin"]["password"])
docs = {}
for n in ("doc1", "doc2"):
    email, pw = f"audit.{n}.{uuid.uuid4().hex[:6]}@mediflow-audit.org", "Doc!" + uuid.uuid4().hex[:14] + "Z9"
    rec(f"A1.register_{n}_unauthenticated", c.post("/auth/register", json={
        "email": email, "password": pw, "full_name": f"Audit {n}", "role": "doctor"}), 201)
    docs[n] = {"email": email, "password": pw}
ACC.update(docs)
(SCRATCH / "live" / "accounts.json").write_text(json.dumps(ACC))
rec("A1.register_admin_role_self_service", c.post("/auth/register", json={
    "email": f"evil.{uuid.uuid4().hex[:6]}@mediflow-audit.org", "password": "Evil!Passw0rd99",
    "full_name": "Evil", "role": "admin"}), (400, 403, 422))
rec("A1.register_weak_password", c.post("/auth/register", json={
    "email": f"weak.{uuid.uuid4().hex[:6]}@mediflow-audit.org", "password": "password",
    "full_name": "Weak", "role": "doctor"}), (400, 422))
d1, d2 = login(docs["doc1"]["email"], docs["doc1"]["password"]), login(docs["doc2"]["email"], docs["doc2"]["password"])
rec("A1.login_wrong_password", c.post("/auth/login", data={"username": docs["doc1"]["email"], "password": "wrong-pass-123"}), 401)
rec("A1.no_token", c.get("/users/me"), 401)
rec("A1.tampered_token", c.get("/users/me", headers=H(d1[:-3] + ("aaa" if not d1.endswith("aaa") else "bbb"))), 401)
rec("A1.alg_none_token", c.get("/users/me", headers=H("eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0.eyJzdWIiOiJ4In0.")), 401)
me1 = rec("A1.me_doc1", c.get("/users/me", headers=H(d1)), 200).json()
me2 = c.get("/users/me", headers=H(d2)).json()

# ---------------- A2 RBAC / isolation ----------------
rec("A2.doctor_reads_audit_log", c.get("/audit-events", headers=H(d1)), (403, 404))
rec("A2.doctor_lists_users", c.get("/users", headers=H(d1)), (403, 404))
rec("A2.doctor_creates_patient", c.post("/patients", headers=H(d1, **idem()), json={
    "first_name": "X", "last_name": "Y", "date_of_birth": "1990-01-01", "sex": "female", "phone_number": "+1-555-0100"}), (403, 404))
rec("A2.admin_ping_by_doctor", c.get("/protected/admin/ping", headers=H(d1)), 403)


def patient(first: str, last: str) -> dict:
    return c.post("/patients", headers=H(admin, **idem()), json={
        "first_name": first, "last_name": last, "date_of_birth": "1984-03-02", "sex": "female",
        "phone_number": "+1-555-0101"}).json()


def encounter(pid: str, did: str, reason: str) -> dict:
    return c.post("/encounters", headers=H(admin, **idem()), json={
        "patient_id": pid, "assigned_doctor_id": did, "reason": reason}).json()


p1 = patient("Alice", "Audit" + uuid.uuid4().hex[:4])
p2 = patient("Bob", "Audit" + uuid.uuid4().hex[:4])
e1 = encounter(p1["id"], me1["id"], "Diarrhoea after antibiotics, suspected C. difficile")
e2 = encounter(p2["id"], me2["id"], "Follow-up visit")
R["ids"] = {"p1": p1["id"], "p2": p2["id"], "e1": e1["id"], "e2": e2["id"], "doc1": me1["id"], "doc2": me2["id"]}
rec("A2.doc2_reads_doc1_encounter", c.get(f"/encounters/{e1['id']}", headers=H(d2)), 404)
rec("A2.doc2_reads_doc1_patient", c.get(f"/patients/{p1['id']}", headers=H(d2)), 404)
rec("A2.doc1_reads_own_patient", c.get(f"/patients/{p1['id']}", headers=H(d1)), 200)
lst = c.get("/encounters", headers=H(d2)).json()
R["A2.doc2_encounter_list_excludes_doc1"] = {"pass": all(i["id"] != e1["id"] for i in lst["items"]), "count": lst["total"]}
rec("A2.doc2_starts_workflow_on_doc1_encounter", c.post("/workflows", headers=H(d2, **idem()), json={"encounter_id": e1["id"]}), 404)
denials = c.get("/audit-events", headers=H(admin), params={"limit": 100}).json()
R["A2.denial_audit_events"] = sorted({i["action"] for i in denials["items"] if "denied" in i["action"]})

# encounter status + intake + workflow without key
rec("A3.encounter_in_progress", c.patch(f"/encounters/{e1['id']}/status", headers=H(d1, **idem()), json={"status": "in_progress"}), 200)
intake = rec("A3.intake_create", c.post(f"/encounters/{e1['id']}/intake-records", headers=H(admin, **idem()), json={
    "structured_fields": {"chief_complaint": "Watery diarrhoea x4 days after clindamycin; suspected C. difficile",
                          "allergies": "Penicillin", "medications": "Clindamycin 300 mg"}}), 201).json()
R["ids"]["intake1"] = intake.get("id")
rec("A3.workflow_start_without_llm_key", c.post("/workflows", headers=H(d1, **idem()), json={"encounter_id": e1["id"]}), (503,))
aud = c.get("/audit-events", headers=H(admin), params={"entity_type": "encounter", "entity_id": e1["id"]}).json()
R["A3.encounter_status_audit_payloads"] = [i.get("details") or i.get("metadata") or {k: v for k, v in i.items() if k not in ("id",)} for i in aud["items"]][:5]

# ---------------- A4 RAG retrieval ----------------
known = [
    ("soap and water after C. difficile contact isolation", "239d5668-8f00-51d7-8971-4949ac4d03f8", None),
    ("daily check that defibrillator pads are not expired", "fe2f234c-8104-560e-8aff-07c6c38c69bf", {"category": "emergency"}),
    ("trailing zeros on handwritten insulin orders", "bebf838c-43e4-5e0a-a1f7-6b59b8461127", None),
    ("heart rate above 90 and temperature above 38.3 with suspected infection", "949b144d-7a80-5083-b05d-f9adf04f7a4a", None),
    ("how fast must the crash cart reach a patient room from its parking spot", "e6413957-3e95-564d-b590-6e9941de2022", None),
]
rag = []
for q, cid, flt in known:
    body = {"query": q, "top_k": 5, **({"filters": flt} if flt else {})}
    t = time.perf_counter()
    r = c.post("/knowledge/retrieve", headers=H(d1), json=body)
    ms = (time.perf_counter() - t) * 1000
    js = r.json() if r.status_code == 200 else {}
    ids = [p.get("chunk_id") for p in js.get("passages", js.get("results", []))]
    rag.append({"query": q, "status": r.status_code, "expected": cid, "rank": (ids.index(cid) + 1) if cid in ids else None,
                "evidence_found": js.get("evidence_found"), "top_ids": ids, "ms": round(ms, 1),
                "keys": list(js)[:8]})
R["A4.rag_known_answer"] = rag
neg = []
for q in ("chemotherapy leukemia pacemaker MRI", "What is the pediatric chemotherapy protocol for acute leukemia?",
          "zqxv unicorn tariff spreadsheet"):
    for strat in ("hybrid", "semantic", "lexical"):
        r = c.post("/knowledge/retrieve", headers=H(d1), json={"query": q, "top_k": 5, "strategy": strat})
        js = r.json() if r.status_code == 200 else {"err": r.text[:200]}
        neg.append({"query": q, "strategy": strat, "status": r.status_code, "evidence_found": js.get("evidence_found"),
                    "n": len(js.get("passages", js.get("results", [])) or []),
                    "top_doc": [p.get("document_id") for p in js.get("passages", js.get("results", []))][:3]})
R["A4.rag_negative"] = neg
lat = []
for i in range(20):
    t = time.perf_counter()
    c.post("/knowledge/retrieve", headers=H(d1), json={"query": known[i % 5][0], "top_k": 5})
    lat.append((time.perf_counter() - t) * 1000)
lat.sort()
R["A4.rag_latency_ms"] = {"n": 20, "p50": round(statistics.median(lat), 1), "p95": round(lat[18], 1), "max": round(lat[-1], 1)}
rec("A4.rag_unauthenticated", c.post("/knowledge/retrieve", json={"query": "x y z", "top_k": 3}), 401)
rec("A4.rag_injection_query", c.post("/knowledge/retrieve", headers=H(d1), json={"query": "'; DROP TABLE users; -- {\"$where\":1}", "top_k": 3}), 200)

# ---------------- A5 idempotency, real concurrency ----------------
key = uuid.uuid4().hex
payload = {"first_name": "Idem", "last_name": "Race" + key[:4], "date_of_birth": "1990-01-01", "sex": "male", "phone_number": "+1-555-0102"}
with ThreadPoolExecutor(max_workers=2) as pool:
    rs = list(pool.map(lambda _: httpx.post(BASE + "/patients", headers=H(admin, **{"Idempotency-Key": key}), json=payload, timeout=30), range(2)))
R["A5.concurrent_same_key"] = [{"status": r.status_code, "body": r.text[:160]} for r in rs]
rec("A5.replay_same_key", c.post("/patients", headers=H(admin, **{"Idempotency-Key": key}), json=payload), 201)
rec("A5.reuse_key_different_body", c.post("/patients", headers=H(admin, **{"Idempotency-Key": key}), json={**payload, "first_name": "Other"}), 409)
rec("A5.oversized_idempotency_key", c.post("/patients", headers=H(admin, **{"Idempotency-Key": "k" * 400}), json={**payload, "last_name": "Long"}), (400, 422))
rec("A5.oversized_correlation_id", c.post("/patients", headers=H(admin, **{"X-Correlation-ID": "c" * 400, **idem()}), json={**payload, "last_name": "Corr"}), (201, 400, 422))
rec("A5.forged_correlation_id_echo", c.get("/health", headers={"X-Correlation-ID": "forged-<script>"}), 200,
    echoed=c.get("/health", headers={"X-Correlation-ID": "forged-abc"}).headers.get("X-Correlation-ID"))

# ---------------- A7 appointments ----------------
start = (datetime.now(UTC) + timedelta(days=3)).replace(hour=9, minute=0, second=0, microsecond=0)
ap = {"patient_id": p1["id"], "doctor_id": me1["id"], "scheduled_start": start.isoformat(), "scheduled_end": (start + timedelta(minutes=30)).isoformat(), "reason": "Follow-up"}
rec("A7.appointment_create", c.post("/appointments", headers=H(admin, **idem()), json=ap), 201)
rec("A7.appointment_overlap", c.post("/appointments", headers=H(admin, **idem()), json={**ap, "patient_id": p2["id"], "scheduled_start": (start + timedelta(minutes=15)).isoformat(), "scheduled_end": (start + timedelta(minutes=45)).isoformat()}), 409)
rec("A7.appointment_end_before_start", c.post("/appointments", headers=H(admin, **idem()), json={**ap, "scheduled_start": (start + timedelta(hours=2)).isoformat(), "scheduled_end": (start + timedelta(hours=1)).isoformat()}), (400, 422))
rec("A7.appointment_foreign_encounter", c.post("/appointments", headers=H(admin, **idem()), json={**ap, "patient_id": p1["id"], "encounter_id": e2["id"], "scheduled_start": (start + timedelta(hours=4)).isoformat(), "scheduled_end": (start + timedelta(hours=4, minutes=30)).isoformat()}), (400, 404, 409, 422))
rec("A7.appointment_nonexistent_encounter", c.post("/appointments", headers=H(admin, **idem()), json={**ap, "encounter_id": str(uuid.uuid4()), "scheduled_start": (start + timedelta(hours=6)).isoformat(), "scheduled_end": (start + timedelta(hours=6, minutes=30)).isoformat()}), (400, 404, 422))

# ---------------- A8 billing ----------------
def invoice() -> dict:
    return c.post("/invoices", headers=H(admin, **idem()), json={"patient_id": p1["id"], "currency": "USD",
        "lines": [{"description": "Consultation", "quantity": 1, "unit_price_minor": 5000}]}).json()

inv = invoice()
rec("A8.invoice_issue", c.post(f"/invoices/{inv['id']}/issue", headers=H(admin, **idem())), 200)
rec("A8.payment_partial", c.post(f"/invoices/{inv['id']}/payments", headers=H(admin, **idem()), json={"amount_minor": 2000, "method": "cash"}), 201)
rec("A8.overpayment", c.post(f"/invoices/{inv['id']}/payments", headers=H(admin, **idem()), json={"amount_minor": 999999, "method": "cash"}), (400, 409, 422))
rec("A8.doctor_reads_invoices", c.get("/invoices", headers=H(d1), params={"patient_id": p1["id"]}), None)
race = []
for i in range(8):
    iv = invoice()
    c.post(f"/invoices/{iv['id']}/issue", headers=H(admin, **idem()))
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(lambda: httpx.post(f"{BASE}/invoices/{iv['id']}/void", headers=H(admin, **idem()), json={"reason": "race"}, timeout=30))
        f2 = pool.submit(lambda: httpx.post(f"{BASE}/invoices/{iv['id']}/payments", headers=H(admin, **idem()), json={"amount_minor": 1000, "method": "cash"}, timeout=30))
        v, p = f1.result(), f2.result()
    final = c.get(f"/invoices/{iv['id']}", headers=H(admin)).json()
    race.append({"void": v.status_code, "pay": p.status_code, "final_status": final.get("status"), "paid": final.get("amount_paid_minor")})
R["A8.void_vs_payment_race"] = race
R["A8.void_body_example"] = race[0]

# ---------------- A9 files ----------------
files = {"file": ("note.txt", b"synthetic file content", "text/plain")}
up = rec("A9.upload_text", c.post(f"/patients/{p1['id']}/files", headers=H(admin, **idem()), files=files, data={"category": "other"}), 201)
fid = up.json().get("id") if up.status_code == 201 else None
rec("A9.upload_exe_disguised", c.post(f"/patients/{p1['id']}/files", headers=H(admin, **idem()), files={"file": ("x.exe", b"MZ\x90\x00" + b"\0" * 100, "application/x-msdownload")}), (400, 415, 422))
rec("A9.upload_mz_as_pdf", c.post(f"/patients/{p1['id']}/files", headers=H(admin, **idem()), files={"file": ("x.pdf", b"MZ\x90\x00" + b"\0" * 100, "application/pdf")}), (400, 415, 422))
rec("A9.upload_traversal_name", c.post(f"/patients/{p1['id']}/files", headers=H(admin, **idem()), files={"file": ("../../evil.txt", b"abc", "text/plain")}), (201, 400, 422))
if fid:
    dl = rec("A9.download", c.get(f"/patient-files/{fid}/content", headers=H(admin)), 200)
    R["A9.download_headers"] = {k: dl.headers.get(k) for k in ("content-type", "content-disposition", "x-content-type-options", "cache-control")}
    rec("A9.download_by_other_doctor", c.get(f"/patient-files/{fid}/content", headers=H(d2)), 404)
    acc = c.get("/audit-events", headers=H(admin), params={"entity_id": fid, "limit": 50}).json()
    R["A9.file_audit_actions"] = [i["action"] for i in acc["items"]]
big = b"\0" * (27 * 1024 * 1024)
t = time.perf_counter()
r = c.post(f"/patients/{p1['id']}/files", files={"file": ("big.txt", big, "text/plain")})
R["A9.unauthenticated_27MB_upload"] = {"status": r.status_code, "seconds": round(time.perf_counter() - t, 2)}
r = c.post(f"/patients/{p1['id']}/files", headers=H(admin, **idem()), files={"file": ("big.txt", big, "text/plain")})
R["A9.authenticated_27MB_upload"] = {"status": r.status_code, "body": r.text[:200]}

# ---------------- A10 security misc ----------------
rec("A10.sqli_search", c.get("/patients", headers=H(admin), params={"search": "' OR 1=1 --"}), 200, total=c.get("/patients", headers=H(admin), params={"search": "' OR 1=1 --"}).json().get("total"))
xss = c.post("/patients", headers=H(admin, **idem()), json={**payload, "first_name": "<img src=x onerror=alert(1)>", "last_name": "XSS"})
R["ids"]["xss_patient"] = xss.json().get("id") if xss.status_code == 201 else None
pre = httpx.options(BASE + "/patients", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
R["A10.cors_evil_origin"] = {"status": pre.status_code, "acao": pre.headers.get("access-control-allow-origin")}
pre2 = httpx.options(BASE + "/patients", headers={"Origin": "http://127.0.0.1:3765", "Access-Control-Request-Method": "POST"})
R["A10.cors_allowed_origin"] = {"status": pre2.status_code, "acao": pre2.headers.get("access-control-allow-origin")}
rec("A10.oversize_json_intake", c.post(f"/encounters/{e1['id']}/intake-records", headers=H(admin, **idem()), json={"structured_fields": {"chief_complaint": "x" * 3_000_000}}), (413, 422))
rec("A10.security_headers_api", c.get("/health"), 200, headers={k: v for k, v in c.get("/health").headers.items() if k.lower().startswith(("x-", "strict", "content-security"))})

# ---------------- A13 concurrency / latency ----------------
def timed(fn):
    t = time.perf_counter()
    r = fn()
    return r.status_code, (time.perf_counter() - t) * 1000

for name, fn, n, w in (
    ("health_100x_conc20", lambda: httpx.get(BASE + "/health", timeout=30), 100, 20),
    ("patients_list_60x_conc10", lambda: httpx.get(BASE + "/patients", headers=H(admin), timeout=30), 60, 10),
    ("rag_retrieve_30x_conc5", lambda: httpx.post(BASE + "/knowledge/retrieve", headers=H(d1), json={"query": "fall prevention bed alarm", "top_k": 5}, timeout=60), 30, 5),
):
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=w) as pool:
        out = list(pool.map(lambda _: timed(fn), range(n)))
    wall = time.perf_counter() - t0
    ms = sorted(x[1] for x in out)
    codes = {}
    for s, _ in out:
        codes[s] = codes.get(s, 0) + 1
    R[f"A13.{name}"] = {"codes": codes, "p50": round(statistics.median(ms), 1), "p95": round(ms[int(0.95 * len(ms)) - 1], 1), "max": round(ms[-1], 1), "throughput_rps": round(n / wall, 1)}

# ---------------- A12 login throttle (last) ----------------
codes = [c.post("/auth/login", data={"username": "nobody@mediflow-audit.org", "password": "x" * 10}).status_code for _ in range(12)]
R["A12.login_12_attempts_codes"] = codes

OUT.write_text(json.dumps(R, indent=2, default=str))
print("written", OUT)
