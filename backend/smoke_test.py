"""End-to-end smoke test for the HL verifier — run `python smoke_test.py`.

Needs NO Gemini, NO Document AI and NO real data: it spins the whole app up
against a throwaway temp directory (your real review.db / cache / data are
never touched) and checks that every layer behaves: auth, RBAC, the dynamic
checklist, the case lifecycle through the background-jobs layer, decisions
with token identity, proof/calculation blocks, seed-sync and the login
throttle. Expect the last line to read `48/48 checks passed`.
"""
import os
import sys
import tempfile
import time
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="hlv_smoke_")
os.environ["HL_DATA_DIR"] = os.path.join(TMP, "data")
os.environ["HL_CACHE_DIR"] = os.path.join(TMP, "cache")
os.environ["HL_DB_PATH"] = os.path.join(TMP, "review.db")
os.environ["HL_VEC_DB_PATH"] = os.path.join(TMP, "vectors.db")
os.environ["HL_AUTH_SECRET_PATH"] = os.path.join(TMP, "auth_secret.key")
os.environ["HL_ADMIN_PASSWORD"] = "AdminBoot@1"

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi.testclient import TestClient
from hl_verifier.api.app import app

PASSED = []
def check(name, cond, detail=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail and not cond else ""))
    PASSED.append(bool(cond))

with TestClient(app) as c:
    # --- unauthenticated requests are rejected -------------------------------
    r = c.get("/api/cases")
    check("unauthenticated GET /api/cases -> 401", r.status_code == 401, r.text)
    r = c.get("/")
    check("console page is public", r.status_code == 200)
    r = c.get("/api/health")
    check("health endpoint is public and reports dependencies",
          r.status_code == 200 and "gemini" in r.json() and "docai" in r.json(),
          r.text)

    # --- admin bootstrap + login ---------------------------------------------
    r = c.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    check("wrong password -> 401", r.status_code == 401)
    r = c.post("/api/auth/login", json={"username": "admin", "password": "AdminBoot@1"})
    check("admin login", r.status_code == 200, r.text)
    admin_tok = r.json()["token"]
    check("login sets session cookie", "hl_session" in r.cookies)
    A = {"Authorization": "Bearer " + admin_tok}

    r = c.get("/api/auth/me", headers=A)
    check("me() returns admin with checklist power",
          r.status_code == 200 and r.json()["user"]["role"] == "admin"
          and r.json()["user"]["can_edit_checklist"] is True, r.text)

    # --- the session cookie is a first-class credential ------------------------------
    # (the Workbench inverting proxy strips Authorization headers, so every
    # route must work with the HttpOnly cookie; writes need the CSRF header)
    r = c.get("/api/cases")   # cookie from login; NO Authorization header
    check("cookie-only GET works (proxy strips Authorization headers)",
          r.status_code == 200, f"{r.status_code} {r.text[:120]}")
    r = c.post("/api/cases")  # cookie only, no CSRF header
    check("cookie-only WRITE without CSRF header -> 401",
          r.status_code == 401, f"{r.status_code} {r.text[:120]}")
    r = c.post("/api/cases", headers={"X-Requested-With": "hl-console"})
    check("cookie-only WRITE with CSRF header works",
          r.status_code == 200, f"{r.status_code} {r.text[:120]}")
    # The Workbench proxy can REPLACE the Authorization header with Google's
    # own token — a bearer that fails validation must fall through to the
    # cookie instead of 401ing the request.
    G = {"Authorization": "Bearer ya29.google-proxy-replaced-token"}
    r = c.get("/api/cases", headers=G)
    check("foreign bearer + valid cookie falls through to cookie auth",
          r.status_code == 200, f"{r.status_code} {r.text[:120]}")
    r = c.post("/api/cases",
               headers=dict(G, **{"X-Requested-With": "hl-console"}))
    check("write with replaced header still works via cookie + CSRF header",
          r.status_code == 200, f"{r.status_code} {r.text[:120]}")

    # --- user management -------------------------------------------------------
    r = c.post("/api/admin/users", headers=A,
               json={"username": "asha", "password": "checker@123", "role": "checker"})
    check("admin creates checker", r.status_code == 200, r.text)
    r = c.post("/api/admin/users", headers=A,
               json={"username": "bad", "password": "short", "role": "checker"})
    check("short password rejected", r.status_code == 400)

    r = c.post("/api/auth/login", json={"username": "asha", "password": "checker@123"})
    check("checker login", r.status_code == 200, r.text)
    B = {"Authorization": "Bearer " + r.json()["token"]}

    r = c.get("/api/admin/users", headers=B)
    check("checker cannot manage users -> 403", r.status_code == 403)

    # --- dynamic checklist + permissions ---------------------------------------
    r = c.get("/api/checklist", headers=B)
    check("checker can VIEW checklist", r.status_code == 200
          and len(r.json()["items"]) > 20, r.text[:200])
    check("checklist view says cannot edit", r.json()["can_edit"] is False)
    v0 = r.json()["version"]

    r = c.post("/api/checklist", headers=B,
               json={"text": "Property tax receipt in borrower name",
                     "mode": "ai_check", "docs": ["sanction"]})
    check("checker cannot ADD before grant -> 403", r.status_code == 403)

    r = c.post("/api/admin/users/asha/permission", headers=A,
               json={"can_edit_checklist": True})
    check("admin grants checklist permission", r.status_code == 200
          and r.json()["user"]["can_edit_checklist"] is True, r.text)

    r = c.post("/api/checklist", headers=B,
               json={"text": "Property tax receipt in borrower name",
                     "criteria": "Receipt present, borrower named, dated within 1 year",
                     "mode": "ai_check", "docs": ["sanction", "legal"]})
    check("checker (granted) adds AI checkpoint", r.status_code == 200, r.text)
    new_id = r.json()["item"]["item_id"]
    check("custom id is X-prefixed", new_id.startswith("X"), new_id)

    r = c.patch(f"/api/checklist/{new_id}", headers=B,
                json={"text": "Property tax receipt is in the borrower's name"})
    check("edit custom checkpoint", r.status_code == 200, r.text)

    r = c.patch("/api/checklist/A1", headers=B, json={"docs": ["rcu"]})
    check("cannot change docs of built-in -> 400", r.status_code == 400)

    r = c.get("/api/checklist", headers=A)
    check("checklist version bumped", r.json()["version"] > v0,
          f"{v0} -> {r.json()['version']}")

    r = c.get("/api/checklist/audit", headers=B)
    check("checklist audit visible to editor", r.status_code == 200
          and len(r.json()["history"]) >= 2, r.text[:200])

    # revoke and confirm it bites immediately
    r = c.post("/api/admin/users/asha/permission", headers=A,
               json={"can_edit_checklist": False})
    r = c.post("/api/checklist", headers=B,
               json={"text": "x", "mode": "manual", "docs": []})
    check("revoke takes effect immediately -> 403", r.status_code == 403)

    # --- case lifecycle through the jobs layer -----------------------------------
    r = c.post("/api/cases", headers=A)
    check("create case", r.status_code == 200, r.text)
    cid = r.json()["case_id"]

    payload = None
    for _ in range(40):
        r = c.get(f"/api/cases/{cid}", headers=A)
        payload = r.json()
        if payload.get("state") == "ready":
            break
        time.sleep(0.25)
    check("case evaluates to ready via background job",
          payload is not None and payload.get("state") == "ready",
          str(payload)[:300])
    check("case_summary present with fields",
          isinstance(payload.get("case_summary"), dict)
          and len(payload["case_summary"].get("fields", [])) >= 10)
    check("compliance (OTC/PDD) block present",
          isinstance(payload.get("compliance"), dict)
          and "entries" in payload["compliance"]
          and {"otc", "pdd", "unclassified"} <= set(payload["compliance"]),
          str(payload.get("compliance"))[:200])
    check("new built-in I4 (affidavit completeness) in evaluation",
          any(it["id"] == "I4" for it in payload["items"]))
    check("custom AI checkpoint included and DOCUMENT_MISSING (no docs)",
          any(it["id"] == new_id and it["status"] == "document_missing"
              for it in payload["items"]),
          str([ (it["id"], it["status"]) for it in payload["items"] if it["id"] == new_id ]))

    # --- foolproof proofs: every computed verdict carries its working ---------------
    from hl_verifier.checklist import CHECKLIST
    from hl_verifier.extraction import DocumentExtraction, ExtractedField
    from hl_verifier.pipeline import evaluate as _ev
    from hl_verifier.rules import reconciliation as _rc

    # 1. Conditional item proves its applicability arithmetic through the API.
    b7 = next(it for it in payload["items"] if it["id"] == "B7")
    b7_calc = (b7.get("extra") or {}).get("calculation") or {}
    check("conditional item shows its applicability arithmetic (B7 vs 5 Cr)",
          "Applicability" in b7_calc.get("title", "")
          and "5,00,00,000" in b7_calc.get("formula", ""),
          str(b7.get("extra"))[:250])

    # 2. Auto-doc verdicts explain HOW they were decided (rule basis + raw value).
    rcu_item = next(it for it in CHECKLIST if it.rule == "rcu_clear")
    fake_rcu = DocumentExtraction(doc_key="rcu", fields={
        "verdict": ExtractedField(value="Positive", page=2,
                                  snippet="RCU verdict: Positive", source="rcu")})
    row = _ev._evaluate_item(rcu_item, {"rcu": fake_rcu}, {})
    row_calc = row["extra"].get("calculation") or {}
    check("auto-doc line carries a 'How this was decided' basis",
          row["status"] == "verified"
          and row_calc.get("title") == "How this was decided"
          and "negative" in row_calc.get("formula", "")
          and row_calc.get("steps") and row_calc["steps"][0]["value"] == "Positive",
          str(row.get("extra"))[:250])

    # 3. Recon calc blocks state the matching rule and the verbatim printed values.
    amt_item = next(it for it in CHECKLIST if it.rule == "recon_sanctioned_amount")
    fake_sanction = DocumentExtraction(doc_key="sanction", fields={
        "sanctioned_amount": ExtractedField(
            value="Rs. 45,00,000 (Forty Five Lakh Only)", page=1, source="sanction")})
    fake_drl = DocumentExtraction(doc_key="drl", fields={
        "requested_amount": ExtractedField(value="4500000", page=1, source="drl")})
    res = _rc.recon_sanctioned_amount(amt_item,
                                      {"sanction": fake_sanction, "drl": fake_drl})
    calc = res.extra.get("calculation") or {}
    check("recon proof states rule + tolerance + as-printed values",
          res.status.value == "verified"
          and "≤ ₹1" in calc.get("formula", "")
          and calc.get("steps")
          and calc["steps"][0].get("raw", "").startswith("Rs. 45,00,000"),
          str(calc)[:300])

    # 4. LTV proof shows the formula, the division and the review threshold.
    ltv_item = next(it for it in CHECKLIST if it.rule == "recon_ltv")
    fake_tech = DocumentExtraction(doc_key="technical", fields={
        "market_value": ExtractedField(value="Rs. 60,00,000", page=3,
                                       source="technical")})
    res = _rc.recon_ltv(ltv_item, {"sanction": fake_sanction, "technical": fake_tech})
    calc = res.extra.get("calculation") or {}
    check("LTV proof shows formula, working and threshold",
          "LTV = sanctioned loan ÷" in calc.get("formula", "")
          and "= 75.0%" in calc.get("result", "")
          and "90%" in calc.get("formula", ""),
          str(calc)[:300])

    # 5. Case-summary LTV includes the division working, not just the answer.
    summ = _ev.build_case_summary(
        {"sanction": fake_sanction, "technical": fake_tech}, {})
    ltv_field = next(f for f in summ["fields"] if f["label"].startswith("LTV"))
    check("case summary LTV includes the working (loan ÷ valuation)",
          ltv_field["value"] == "75.0%"
          and ltv_field.get("detail", "").startswith("= ₹45,00,000"),
          str(ltv_field))

    # --- decisions: identity from the token ---------------------------------------
    item = next(it for it in payload["items"] if it["status"] == "document_missing")
    r = c.post(f"/api/cases/{cid}/decision", headers=B,
               json={"item_id": item["id"], "action": "accept"})
    check("invalid action for status -> 400", r.status_code == 400)
    r = c.post(f"/api/cases/{cid}/decision", headers=B,
               json={"item_id": item["id"], "action": "waive", "note": "test waiver"})
    check("valid decision recorded", r.status_code == 200, r.text[:300])
    check("reviewer identity comes from token",
          r.json()["item"]["decision"]["reviewer"] == "asha",
          r.text[:200])

    r = c.get(f"/api/cases/{cid}/audit", headers=A)
    check("audit trail has the decision", r.status_code == 200
          and any(h["item_id"] == item["id"] and h["reviewer"] == "asha"
                  for h in r.json()["history"]))

    r = c.post(f"/api/cases/{cid}/accept-auto-verified", headers=B)
    check("bulk accept endpoint works (no body needed)", r.status_code == 200, r.text[:200])

    # --- whole-case review degrades without Gemini --------------------------------
    r = c.post(f"/api/cases/{cid}/case-review", headers=A)
    check("case review degrades gracefully without Gemini",
          r.status_code == 200 and "error" in r.json(), r.text[:200])

    # --- checklist edit invalidates evaluation (version fingerprint) --------------
    r = c.post(f"/api/checklist/{new_id}/active", headers=A, json={"active": False})
    check("admin deactivates custom checkpoint", r.status_code == 200, r.text[:200])
    payload = None
    for _ in range(40):
        r = c.get(f"/api/cases/{cid}", headers=A)
        payload = r.json()
        if payload.get("state") == "ready":
            break
        time.sleep(0.25)
    check("deactivated checkpoint disappears from evaluation",
          payload.get("state") == "ready"
          and not any(it["id"] == new_id for it in payload["items"]))

    # --- deactivating a user kills their session immediately -----------------------
    r = c.post("/api/admin/users/asha/active", headers=A, json={"active": False})
    check("admin deactivates user", r.status_code == 200)
    r = c.get("/api/cases", headers=B)
    check("deactivated user is locked out immediately", r.status_code == 401)

    # --- document route accepts the cookie (iframe path) ---------------------------
    r = c.get(f"/api/cases/{cid}/document/sanction")  # jar cookie = DEACTIVATED asha
    check("deactivated user's cookie is blocked from documents too",
          r.status_code == 401, f"{r.status_code}")
    r = c.post("/api/auth/login",
               json={"username": "admin", "password": "AdminBoot@1"})
    check("admin re-login refreshes the session cookie", r.status_code == 200)
    r = c.get(f"/api/cases/{cid}/document/sanction")
    check("document route via cookie auth answers (404 doc-not-in-case is fine)",
          r.status_code in (200, 404), f"{r.status_code}")

    # --- seed-sync: a new built-in checkpoint appears in an EXISTING db -------------
    import sqlite3 as _sq
    from hl_verifier import config as _cfg
    from hl_verifier.storage import checklist_store as _cs
    _conn = _sq.connect(str(_cfg.DB_PATH))
    _conn.execute("DELETE FROM checklist_items WHERE item_id = 'I4'")
    _conn.commit(); _conn.close()
    _cs.init_checklist()   # simulates restarting after a code upgrade
    r = c.get("/api/checklist", headers=A)
    check("seed-sync restores new built-in items on existing DBs",
          any(it["item_id"] == "I4" for it in r.json()["items"]))

    # --- Sort & split: any-named / combined PDF -> typed documents -------------------
    import io
    from PyPDF2 import PdfWriter as _PW
    _w = _PW()
    for _ in range(3):
        _w.add_blank_page(width=300, height=300)
    _buf = io.BytesIO()
    _w.write(_buf)
    combo_bytes = _buf.getvalue()

    r = c.post(f"/api/cases/{cid}/files", headers=A,
               files={"file": ("Loan File FINAL scan (3).pdf", combo_bytes,
                               "application/pdf")})
    check("untyped upload accepted (no naming convention needed)",
          r.status_code == 200
          and r.json()["filename"].startswith("unsorted__"), r.text)
    combo_name = r.json()["filename"]

    payload = None
    for _ in range(40):
        r = c.get(f"/api/cases/{cid}", headers=A)
        payload = r.json()
        if payload.get("state") == "ready":
            break
        time.sleep(0.25)
    check("untyped file shows as unrecognised (awaiting sort & split)",
          payload.get("state") == "ready"
          and combo_name in (payload.get("documents_unrecognised") or []),
          str(payload.get("documents_unrecognised")))

    r = c.get(f"/api/cases/{cid}/document/{combo_name}", headers=A)
    check("original combined PDF is viewable for boundary verification",
          r.status_code == 200, f"{r.status_code}")

    r = c.post(f"/api/cases/{cid}/split/propose", headers=A,
               json={"filename": combo_name})
    check("split proposal degrades without Gemini (plan + error, manual path)",
          r.status_code == 200 and r.json().get("pages") == 3
          and "error" in r.json(), r.text[:200])

    r = c.post(f"/api/cases/{cid}/split/apply", headers=A,
               json={"filename": combo_name,
                     "segments": [{"doc_type": "sanction", "start": 1, "end": 2},
                                  {"doc_type": "drl", "start": 2, "end": 3}]})
    check("overlapping segments rejected", r.status_code == 400, r.text[:200])

    r = c.post(f"/api/cases/{cid}/split/apply", headers=A,
               json={"filename": combo_name,
                     "segments": [{"doc_type": "sanction", "start": 1, "end": 1},
                                  {"doc_type": "drl", "start": 2, "end": 3}]})
    check("human-verified split applied (PyPDF2)",
          r.status_code == 200
          and {x["doc_type"] for x in r.json().get("created", [])} == {"sanction", "drl"}
          and r.json().get("original_kept_at", "").startswith("_originals/"),
          r.text[:300])

    payload = None
    for _ in range(40):
        r = c.get(f"/api/cases/{cid}", headers=A)
        payload = r.json()
        if payload.get("state") == "ready":
            break
        time.sleep(0.25)
    check("split parts join the case as typed documents; nothing unrecognised",
          payload.get("state") == "ready"
          and "sanction" in (payload.get("documents_present") or [])
          and "drl" in (payload.get("documents_present") or [])
          and combo_name not in (payload.get("documents_unrecognised") or []),
          str({k: payload.get(k) for k in ("documents_present",
                                           "documents_unrecognised")})[:300])

    # --- login brute-force throttle --------------------------------------------------
    r = c.post("/api/admin/users", headers=A,
               json={"username": "lockme", "password": "locktest@1", "role": "checker"})
    check("throttle test user created", r.status_code == 200, r.text)
    last = None
    for _ in range(6):
        last = c.post("/api/auth/login",
                      json={"username": "lockme", "password": "wrongwrong"})
    check("repeated failures lock the account (429)", last.status_code == 429,
          f"{last.status_code} {last.text}")
    r = c.post("/api/auth/login",
               json={"username": "lockme", "password": "locktest@1"})
    check("even the CORRECT password is throttled while locked",
          r.status_code == 429, f"{r.status_code}")

    # --- first-run setup flow (LAST: wipes the user table) ---------------------------
    _conn = _sq.connect(str(_cfg.DB_PATH))
    _conn.execute("DELETE FROM users")
    _conn.commit(); _conn.close()
    r = c.get("/api/auth/status")
    check("empty install reports needs_setup", r.status_code == 200
          and r.json().get("needs_setup") is True, r.text)
    r = c.post("/api/auth/setup", json={"username": "boss", "password": "short"})
    check("setup rejects a weak password", r.status_code == 400, r.text)
    r = c.post("/api/auth/setup",
               json={"username": "boss", "password": "Secure@123"})
    check("one-time setup creates the first admin and signs them in",
          r.status_code == 200 and r.json()["user"]["role"] == "admin"
          and "token" in r.json(), r.text[:200])
    r = c.post("/api/auth/setup",
               json={"username": "intruder", "password": "Sneaky@123"})
    check("setup is locked forever once an account exists (409)",
          r.status_code == 409, f"{r.status_code} {r.text[:120]}")
    r = c.post("/api/auth/login",
               json={"username": "boss", "password": "Secure@123"})
    check("the setup-created admin can log in normally", r.status_code == 200,
          r.text[:200])

    # --- HL_AUTH_MODE=off: test-only bypass (everything runs as admin) ---------------
    _cfg.AUTH_MODE = "off"
    c.cookies.clear()
    r = c.get("/api/auth/status")
    check("auth-off mode is reported to the console",
          r.status_code == 200 and r.json().get("auth_disabled") is True, r.text)
    r = c.get("/api/cases")   # no token, no cookie, nothing
    check("auth-off: GET works with no credentials at all",
          r.status_code == 200, f"{r.status_code} {r.text[:120]}")
    r = c.post("/api/cases")
    check("auth-off: writes work too (runs as synthetic admin)",
          r.status_code == 200, f"{r.status_code} {r.text[:120]}")
    r = c.get("/api/auth/me")
    check("auth-off: identity is the synthetic admin",
          r.status_code == 200 and r.json()["user"]["username"] == "admin"
          and r.json()["user"]["role"] == "admin", r.text[:200])
    _cfg.AUTH_MODE = "on"
    r = c.get("/api/cases")
    check("auth switches back on cleanly", r.status_code == 401,
          f"{r.status_code}")

print()
n_ok = sum(PASSED)
print(f"{n_ok}/{len(PASSED)} checks passed")
sys.exit(0 if all(PASSED) else 1)
