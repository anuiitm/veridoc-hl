"""
FastAPI surface for the verification console.

Security model (new since the enterprise-readiness pass):
- EVERY /api route except /api/auth/login requires a signed session token
  (Authorization: Bearer <token>). Identity is re-checked against the user
  table on each request, so deactivation/permission changes bite immediately.
- Reviewer identity on decisions comes from the TOKEN, never from the request
  body — the audit trail records who was actually signed in.
- Checklist editing needs the `can_edit_checklist` permission (admins always
  have it; admins grant/revoke it per user). User management is admin-only.
- The PDF viewer runs in an <iframe>, which cannot send an Authorization
  header, so login also sets an HttpOnly cookie that is accepted ONLY by the
  read-only document route (never by state-changing routes, to keep CSRF out).
- `case_id` is validated against the known case list before any path is built,
  which blocks traversal via the path segment; documents are served with a
  belt-and-suspenders containment check.

Concurrency model:
- GET /api/cases/{id} never runs extraction inline: it consults the jobs layer
  (pipeline/jobs.py), which computes each case once in the background and
  serves everyone from the snapshot. The route returns
  {"state": "processing"} while cold and the console polls.

Failures in extraction degrade to manual-review lines upstream, so request
handlers here do not 500 on a Gemini outage.
"""
from __future__ import annotations

import asyncio
import datetime as _dt
import re as _re
import uuid
from pathlib import Path as _Path
from typing import Optional

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from hl_verifier import config
from hl_verifier import extraction
from hl_verifier import security
from hl_verifier.pipeline import assistant
from hl_verifier.pipeline import case_review
from hl_verifier.pipeline import indexing
from hl_verifier.pipeline import jobs
from hl_verifier.pipeline import splitter
from hl_verifier.storage import checklist_store
from hl_verifier.storage import store
from hl_verifier.storage import users
from hl_verifier.storage import vectorstore
from hl_verifier.storage import admin_store
from hl_verifier.api.admin_routes import admin_router
from hl_verifier.pipeline.evaluate import discover_documents, list_cases
from hl_verifier.models import (BULK_ACCEPTABLE, Decision, OBSERVATION_ACTIONS,
                                ReviewAction, VerificationStatus,
                                allowed_actions_for, is_action_allowed)
from hl_verifier.security import (require_admin, require_super_admin, require_checklist_editor,
                                  require_user)

STATIC_DIR = config.WEB_DIR

app = FastAPI(title="HL Document Verification Console")

_SESSION_COOKIE = security.SESSION_COOKIE


@app.on_event("startup")
def _startup() -> None:
    store.init_db()
    vectorstore.init_vs()
    users.init_users()
    checklist_store.init_checklist()
    admin_store.init_admin_db()
    if config.AUTH_MODE == "off":
        print("[auth] *** HL_AUTH_MODE=off — authentication is DISABLED; every "
              "request runs as 'admin'. TEST MODE ONLY — never use this in a "
              "pilot: decisions would not be attributable to a person. ***")


if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(admin_router)


# --- Request bodies ---------------------------------------------------------
class LoginIn(BaseModel):
    username: str
    password: str


class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str


class DecisionIn(BaseModel):
    item_id: str
    action: str
    note: Optional[str] = None


class AskIn(BaseModel):
    question: str
    k: int = 6


class ChecklistAddIn(BaseModel):
    section: Optional[str] = None
    text: str
    mode: str = "ai_check"           # ai_check | manual
    docs: list[str] = []
    criteria: Optional[str] = None


class ChecklistEditIn(BaseModel):
    text: Optional[str] = None
    criteria: Optional[str] = None
    section: Optional[str] = None
    docs: Optional[list[str]] = None


class ActiveIn(BaseModel):
    active: bool


class UserCreateIn(BaseModel):
    username: str
    password: str
    role: str = "verifier"


class PermissionIn(BaseModel):
    can_edit_checklist: bool


class RoleIn(BaseModel):
    role: str

class PasswordIn(BaseModel):
    new_password: str


# --- Helpers ----------------------------------------------------------------
def _require_case(case_id: str) -> None:
    if case_id not in set(list_cases()):
        raise HTTPException(status_code=404, detail="unknown case")


def _evidence_head(item: dict) -> dict:
    ev = item.get("evidence") or []
    return ev[0] if ev else {}


def _attach_case_review(payload: dict, case_id: str) -> dict:
    """Add the cached whole-case AI review (if it matches the current
    documents) plus the checker's decisions on its observations."""
    try:
        fp = case_review.current_fingerprint(case_id)
        review = case_review.read_cached(case_id, fp)
    except Exception:
        review = None
    if review:
        latest = store.latest_decision_per_item(case_id)
        for obs in review.get("observations", []):
            obs["decision"] = latest.get("AI:" + obs.get("id", ""))
            obs["allowed_actions"] = [a.value for a in OBSERVATION_ACTIONS]
    payload["case_review"] = review
    return payload


# --- Ops ---------------------------------------------------------------------
@app.get("/api/health")
def health():
    """Unauthenticated liveness/dependency probe for monitoring."""
    from hl_verifier import docai
    return {
        "ok": True,
        "gemini": extraction.GEMINI_AVAILABLE,
        "docai": docai.DOCAI_AVAILABLE,
        "checklist_version": checklist_store.version(),
    }


@app.exception_handler(Exception)
async def _unhandled_exception(request: Request, exc: Exception):
    """Last-resort net: log the traceback server-side, return clean JSON to the
    client (never a stack trace — it can leak paths/internals)."""
    import traceback
    traceback.print_exc()
    return JSONResponse(status_code=500,
                        content={"detail": "internal server error"})


# --- Auth --------------------------------------------------------------------
@app.get("/api/auth/status")
def auth_status():
    """Public: does this install still need its one-time first-admin setup,
    and is authentication switched off (HL_AUTH_MODE=off, test only)? The
    console shows the setup form / skips login accordingly."""
    if config.AUTH_MODE == "off":
        return {"needs_setup": False, "auth_disabled": True}
    return {"needs_setup": users.count_users() == 0, "auth_disabled": False}


class SetupIn(BaseModel):
    username: str
    password: str


@app.post("/api/auth/setup")
def auth_setup(body: SetupIn):
    """One-time first-run setup: create the FIRST administrator account from
    the console itself — no environment variable, no default password. Locked
    forever once any account exists (409)."""
    try:
        user = users.create_first_admin(body.username, body.password)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    token = security.issue_token(user["username"])
    resp = JSONResponse({"token": token, "user": user})
    resp.set_cookie(_SESSION_COOKIE, token, httponly=True, samesite="lax",
                    max_age=config.TOKEN_TTL_HOURS * 3600, path="/")
    return resp


@app.post("/api/auth/login")
def login(body: LoginIn):
    username = body.username.strip().lower()
    wait = security.login_locked_for(username)
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail=f"too many failed attempts — try again in {wait}s")
    user = users.verify_login(username, body.password)
    if user is None:
        security.record_login_failure(username)
        raise HTTPException(status_code=401, detail="invalid username or password")
    security.clear_login_failures(username)
    token = security.issue_token(user["username"])
    resp = JSONResponse({"token": token, "user": user})
    # HttpOnly cookie for the iframe'd PDF viewer only (see get_document).
    resp.set_cookie(_SESSION_COOKIE, token, httponly=True, samesite="lax",
                    max_age=config.TOKEN_TTL_HOURS * 3600, path="/")
    return resp


@app.post("/api/auth/logout")
def logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(_SESSION_COOKIE, path="/")
    return resp


@app.get("/api/auth/me")
def me(user: dict = Depends(require_user)):
    return {"user": user}


@app.post("/api/auth/change-password")
def change_password(body: ChangePasswordIn, user: dict = Depends(require_user)):
    if users.verify_login(user["username"], body.old_password) is None:
        raise HTTPException(status_code=400, detail="current password is wrong")
    try:
        users.set_password(user["username"], body.new_password, user["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True}


# --- Admin: user management ---------------------------------------------------
@app.get("/api/admin/users")
def admin_list_users(admin: dict = Depends(require_admin)):
    return {"users": users.list_users()}


@app.post("/api/admin/users")
def admin_create_user(body: UserCreateIn, admin: dict = Depends(require_super_admin)):
    try:
        u = users.create_user(body.username, body.password, body.role,
                              actor=admin["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"user": u}


@app.post("/api/admin/users/{username}/permission")
def admin_set_permission(username: str, body: PermissionIn,
                         admin: dict = Depends(require_super_admin)):
    try:
        u = users.set_checklist_permission(username, body.can_edit_checklist,
                                           actor=admin["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"user": u}


@app.post("/api/admin/users/{username}/role")
def admin_set_role(username: str, body: RoleIn,
                     admin: dict = Depends(require_super_admin)):
    try:
        u = users.set_role(username, body.role, actor=admin["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"user": u}

@app.post("/api/admin/users/{username}/active")
def admin_set_active(username: str, body: ActiveIn,
                     admin: dict = Depends(require_super_admin)):
    if username == admin["username"] and not body.active:
        raise HTTPException(status_code=400,
                            detail="you cannot deactivate your own account")
    try:
        u = users.set_active(username, body.active, actor=admin["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"user": u}


@app.post("/api/admin/users/{username}/password")
def admin_set_password(username: str, body: PasswordIn,
                       admin: dict = Depends(require_super_admin)):
    try:
        users.set_password(username, body.new_password, actor=admin["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True}


class UserApiKeyIn(BaseModel):
    api_key: str

@app.post("/api/admin/users/{username}/api-key")
def admin_set_api_key(username: str, body: UserApiKeyIn,
                      admin: dict = Depends(security.require_admin)):
    try:
        u = users.set_api_key(username, body.api_key, actor=admin["username"])
        return {"ok": True, "user": u}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/admin/audit")
def admin_audit(admin: dict = Depends(require_admin)):
    return {"history": users.audit_log()}


# --- Dynamic checklist ----------------------------------------------------------
@app.get("/api/checklist")
def get_checklist(user: dict = Depends(require_user)):
    return {"items": checklist_store.list_items(),
            "version": checklist_store.version(),
            "can_edit": user["role"] == "admin" or user.get("can_edit_checklist"),
            "doc_types": [{"key": k, "label": config.DOC_LABELS.get(k, k)}
                          for k in config.DOC_KEYS]}


@app.post("/api/checklist")
def add_checklist_item(body: ChecklistAddIn,
                       editor: dict = Depends(require_checklist_editor)):
    try:
        item = checklist_store.add_item(body.section or "", body.text, body.mode,
                                        body.docs, body.criteria or "",
                                        actor=editor["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"item": item, "version": checklist_store.version()}


@app.patch("/api/checklist/{item_id}")
def edit_checklist_item(item_id: str, body: ChecklistEditIn,
                        editor: dict = Depends(require_checklist_editor)):
    try:
        item = checklist_store.edit_item(item_id, actor=editor["username"],
                                         text=body.text, criteria=body.criteria,
                                         section=body.section, docs=body.docs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"item": item, "version": checklist_store.version()}


@app.post("/api/checklist/{item_id}/active")
def set_checklist_item_active(item_id: str, body: ActiveIn,
                              editor: dict = Depends(require_checklist_editor)):
    try:
        item = checklist_store.set_active(item_id, body.active,
                                          actor=editor["username"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"item": item, "version": checklist_store.version()}


@app.get("/api/checklist/audit")
def checklist_audit(editor: dict = Depends(require_checklist_editor)):
    return {"history": checklist_store.audit_log()}


# --- Console / cases -------------------------------------------------------------
@app.get("/")
def root():
    idx = STATIC_DIR / "index.html"
    if idx.is_file():
        return FileResponse(str(idx))
    return HTMLResponse(
        "<h1>HL Document Verification Console</h1>"
        "<p>API is running. The review console (static/index.html) is not yet "
        "installed. Available endpoints: <code>/api/cases</code>, "
        "<code>/api/cases/{case_id}</code>.</p>"
    )


@app.get("/api/cases")
def get_cases(user: dict = Depends(require_user)):
    return {"cases": list_cases()}


@app.get("/api/doc-types")
def get_doc_types(user: dict = Depends(require_user)):
    return {"doc_types": [{"key": k, "label": config.DOC_LABELS.get(k, k)}
                          for k in config.DOC_KEYS]}


class CreateCaseIn(BaseModel):
    loan_number: Optional[str] = None

@app.post("/api/cases")
def create_case(body: Optional[CreateCaseIn] = None, user: dict = Depends(require_user)):
    """Create a new, empty case folder and return its id. The id is generated
    server-side or passed as a loan_number."""
    if body and body.loan_number:
        # Sanitize the loan number to be safe as a path segment
        cid = _re.sub(r'[^a-zA-Z0-9_-]', '_', body.loan_number.strip())
        if not cid:
            raise HTTPException(status_code=400, detail="invalid loan number")
    else:
        cid = ("case_" + _dt.datetime.utcnow().strftime("%Y%m%d_%H%M%S")
               + "_" + uuid.uuid4().hex[:6])
    
    case_dir = config.DATA_DIR / cid
    if case_dir.exists():
        # If it exists, we just return the existing case_id (or could throw error)
        return {"case_id": cid}
        
    case_dir.mkdir(parents=True, exist_ok=True)
    return {"case_id": cid}


@app.post("/api/cases/{case_id}/files/{doc_key}")
async def upload_document(case_id: str, doc_key: str,
                          file: UploadFile = File(...),
                          user: dict = Depends(require_user)):
    """Receive one document as a multipart file upload and store it as
    <doc_key>.pdf. Uses python-multipart (installed in the environment)."""
    _require_case(case_id)
    if doc_key not in set(config.DOC_KEYS):
        raise HTTPException(status_code=400, detail="unknown document type")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty upload")
    if len(data) > config.INLINE_MAX_BYTES:
        raise HTTPException(status_code=413,
                            detail="file exceeds inline extraction size limit")
    if data[:1024].find(b"%PDF") == -1:
        raise HTTPException(status_code=400, detail="file does not look like a PDF")
    case_dir = (config.DATA_DIR / case_id).resolve()
    n_existing = sum(1 for p in case_dir.iterdir()
                     if p.is_file() and p.suffix.lower() == ".pdf")
    if n_existing >= config.MAX_DOCS_PER_CASE:
        raise HTTPException(status_code=400,
                            detail=f"case already holds {n_existing} documents "
                                   f"(limit {config.MAX_DOCS_PER_CASE})")
    # A case may legitimately hold several documents of the same type (e.g. a main
    # and a supplementary loan agreement). Give each a unique on-disk name so none
    # overwrites another: first "<type>.pdf", then "<type>__2.pdf", "__3", ...
    if not (case_dir / (doc_key + ".pdf")).exists():
        doc_id = doc_key
    else:
        n = 2
        while (case_dir / f"{doc_key}__{n}.pdf").exists():
            n += 1
        doc_id = f"{doc_key}__{n}"
    dest = (case_dir / (doc_id + ".pdf")).resolve()
    try:
        contained = dest.is_relative_to(case_dir)
    except AttributeError:
        contained = str(dest).startswith(str(case_dir))
    if not contained:
        raise HTTPException(status_code=400, detail="invalid destination path")
    dest.write_bytes(data)
    return {"doc_key": doc_key, "doc_id": doc_id, "size": len(data),
            "filename": file.filename}


@app.post("/api/cases/{case_id}/files")
async def upload_unsorted(case_id: str, file: UploadFile = File(...),
                          user: dict = Depends(require_user)):
    """Upload WITHOUT declaring a document type — for combined/mixed scans
    holding several documents in one PDF, or when the uploader simply does not
    know. No naming convention is required: the file keeps a sanitised version
    of its own name (prefixed 'unsorted__' so discovery treats it as
    unrecognised) and the console's Sort & split flow then classifies it and
    splits it along human-verified boundaries."""
    _require_case(case_id)
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty upload")
    if len(data) > config.INLINE_MAX_BYTES:
        raise HTTPException(status_code=413,
                            detail="file exceeds inline extraction size limit")
    if data[:1024].find(b"%PDF") == -1:
        raise HTTPException(status_code=400, detail="file does not look like a PDF")
    case_dir = (config.DATA_DIR / case_id).resolve()
    n_existing = sum(1 for p in case_dir.iterdir()
                     if p.is_file() and p.suffix.lower() == ".pdf")
    if n_existing >= config.MAX_DOCS_PER_CASE:
        raise HTTPException(status_code=400,
                            detail=f"case already holds {n_existing} documents "
                                   f"(limit {config.MAX_DOCS_PER_CASE})")
    stem = _re.sub(r"[^A-Za-z0-9-]+", "_",
                   _Path(file.filename or "file").stem).strip("_")[:40] or "file"
    base = f"unsorted__{stem}"
    name = base
    k = 2
    while (case_dir / f"{name}.pdf").exists():
        name = f"{base}_{k}"
        k += 1
    dest = (case_dir / f"{name}.pdf").resolve()
    try:
        contained = dest.is_relative_to(case_dir)
    except AttributeError:
        contained = str(dest).startswith(str(case_dir))
    if not contained:
        raise HTTPException(status_code=400, detail="invalid destination path")
    dest.write_bytes(data)
    return {"filename": dest.name, "size": len(data)}


class SplitProposeIn(BaseModel):
    filename: str
    force: bool = False


class SplitSegmentIn(BaseModel):
    doc_type: str
    start: int
    end: int


class SplitApplyIn(BaseModel):
    filename: str
    segments: list[SplitSegmentIn]


@app.post("/api/cases/{case_id}/split/propose")
async def split_propose(case_id: str, body: SplitProposeIn,
                        user: dict = Depends(require_user)):
    """AI reads one (arbitrarily named) PDF in the case and PROPOSES the
    document boundaries inside it — page ranges, types, and the quoted heading
    it relied on. Nothing changes on disk until a human applies the plan."""
    _require_case(case_id)
    try:
        return await splitter.propose_split(case_id, body.filename,
                                            force=body.force)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/cases/{case_id}/split/apply")
async def split_apply(case_id: str, body: SplitApplyIn,
                      user: dict = Depends(require_user)):
    """Execute a HUMAN-CONFIRMED split plan: write one PDF per segment named
    by its document type, keep the original under _originals/ with an audit
    JSON. The case re-evaluates automatically (its file-set fingerprint
    changes)."""
    _require_case(case_id)
    segs = [{"doc_type": s.doc_type, "start": s.start, "end": s.end}
            for s in body.segments]
    try:
        result = await asyncio.to_thread(splitter.apply_split, case_id,
                                         body.filename, segs, user["username"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=501, detail=str(exc))
    return result


@app.post("/api/classify")
async def classify_document(file: UploadFile = File(...),
                            user: dict = Depends(require_user)):
    """Auto-detect a document's type from its content so the upload UI can
    pre-fill it for the reviewer to confirm/override. Stateless: the bytes are
    classified and discarded here; the file is committed later via the
    /files/{doc_key} endpoint under the (possibly corrected) type."""
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty upload")
    if len(data) > config.INLINE_MAX_BYTES:
        raise HTTPException(status_code=413,
                            detail="file exceeds inline extraction size limit")
    if data[:1024].find(b"%PDF") == -1:
        raise HTTPException(status_code=400, detail="file does not look like a PDF")
    result = await asyncio.to_thread(extraction.classify_pdf_sync, data)
    key = result.get("doc_key", "unknown")
    return {
        "filename": file.filename,
        "doc_key": key,
        "label": config.DOC_LABELS.get(key, key),
        "confidence": result.get("confidence", "low"),
        "reason": result.get("reason", ""),
    }


@app.get("/api/cases/{case_id}")
async def get_case(case_id: str, user: dict = Depends(require_user)):
    """Never blocks on extraction: returns the shared snapshot when ready,
    otherwise {"state": "processing"} while the single background computation
    runs (the console polls)."""
    _require_case(case_id)
    payload = await jobs.get_case(case_id, api_key=user.get("api_key"))
    if payload.get("state") == "ready":
        payload = _attach_case_review(payload, case_id)
    return payload


@app.post("/api/cases/{case_id}/retry")
async def retry_case(case_id: str, user: dict = Depends(require_user)):
    """Clear a failed computation so the next GET tries again."""
    _require_case(case_id)
    jobs.retry(case_id)
    return {"ok": True}


@app.get("/api/cases/{case_id}/document/{doc_key}")
def get_document(case_id: str, doc_key: str,
                 user: dict = Depends(require_user)):
    # Read inside an <iframe>, which cannot attach the Authorization header —
    # require_user accepts the HttpOnly session cookie (GET = no CSRF header
    # needed) and enforces the active-account check like every other route.
    _require_case(case_id)
    docs, _ = discover_documents(case_id)
    path = docs.get(doc_key)
    if path is None and doc_key.lower().endswith(".pdf") \
            and "/" not in doc_key and "\\" not in doc_key \
            and not doc_key.startswith("."):
        # Not a recognised doc id — also serve an UNRECOGNISED file by its raw
        # filename (read-only), so the checker can open the original combined
        # PDF at a proposed boundary page and verify the split before applying.
        cand = config.DATA_DIR / case_id / doc_key
        if cand.is_file():
            path = cand
    if path is None:
        raise HTTPException(status_code=404, detail="document not in case")
    rp = path.resolve()
    case_dir = (config.DATA_DIR / case_id).resolve()
    try:
        contained = rp.is_relative_to(case_dir)
    except AttributeError:  # Python < 3.9 fallback
        contained = str(rp).startswith(str(case_dir))
    if not contained or not rp.is_file():
        raise HTTPException(status_code=400, detail="invalid document path")
    resp = FileResponse(str(rp), media_type="application/pdf")
    # Inline so the browser PDF viewer opens it (page jump via URL #fragment).
    resp.headers["Content-Disposition"] = f'inline; filename="{doc_key}.pdf"'
    return resp


# --- Decisions -----------------------------------------------------------------
def _record_observation_decision(case_id: str, body: DecisionIn,
                                 reviewer: str) -> dict:
    """A decision on a whole-case AI observation (item ids 'AI:Ox'). Validated
    against the stored review; audited in the same append-only store."""
    obs_id = body.item_id[3:]
    obs = case_review.find_observation(case_id, obs_id)
    if obs is None:
        raise HTTPException(status_code=404, detail="unknown observation")
    try:
        action = ReviewAction(body.action)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"unknown action '{body.action}'")
    if action == ReviewAction.DECLINE and not body.note:
        raise HTTPException(status_code=400, detail="A note is mandatory when declining.")
    if action not in OBSERVATION_ACTIONS:
        raise HTTPException(
            status_code=400,
            detail={"error": "action not valid for an observation",
                    "allowed": [a.value for a in OBSERVATION_ACTIONS]})
    head = (obs.get("evidence") or [{}])[0]
    store.record_decision(Decision(
        case_id=case_id, item_id=body.item_id, action=action, reviewer=reviewer,
        created_at=Decision.now_iso(), note=body.note,
        ai_status_at_decision=f"observation:{obs.get('severity', '')}",
        ai_finding_at_decision=obs.get("title", ""),
        evidence_doc=head.get("doc_key"), evidence_page=head.get("page"),
        evidence_snippet=head.get("snippet"),
    ))
    latest = store.latest_decision_per_item(case_id)
    obs["decision"] = latest.get(body.item_id)
    obs["allowed_actions"] = [a.value for a in OBSERVATION_ACTIONS]
    return {"observation": obs}


@app.post("/api/cases/{case_id}/decision")
async def post_decision(case_id: str, body: DecisionIn,
                        user: dict = Depends(require_user)):
    _require_case(case_id)
    reviewer = user["username"]   # identity comes from the session, not the body

    if body.item_id.startswith("AI:"):
        return _record_observation_decision(case_id, body, reviewer)

    try:
        action = ReviewAction(body.action)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"unknown action '{body.action}'")

    ev = await jobs.get_ready_case(case_id, api_key=user.get("api_key"))
    if ev is None:
        raise HTTPException(status_code=409,
                            detail="case is still being processed — try again "
                                   "in a moment")
    item = next((it for it in ev["items"] if it["id"] == body.item_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="unknown checklist item")

    status = VerificationStatus(item["status"])
    if not is_action_allowed(status, action):
        raise HTTPException(
            status_code=400,
            detail={"error": "action not valid for status",
                    "status": item["status"],
                    "allowed": allowed_actions_for(status)},
        )

    if action == ReviewAction.DECLINE and not body.note:
        raise HTTPException(status_code=400, detail="A note is mandatory when declining.")

    head = _evidence_head(item)
    store.record_decision(Decision(
        case_id=case_id, item_id=body.item_id, action=action, reviewer=reviewer,
        created_at=Decision.now_iso(), note=body.note,
        ai_status_at_decision=item["status"], ai_finding_at_decision=item["finding"],
        evidence_doc=head.get("doc_key"), evidence_page=head.get("page"),
        evidence_snippet=head.get("snippet"),
    ))

    latest = store.latest_decision_per_item(case_id)
    item["decision"] = latest.get(body.item_id)
    reviewed = sum(1 for it in ev["items"]
                   if latest.get(it["id"]) is not None)
    ev["summary"]["reviewed"] = reviewed
    ev["summary"]["open"] = ev["summary"]["total"] - reviewed
    return {"item": item, "summary": ev["summary"]}


class CaseDecisionIn(BaseModel):
    action: str  # "accept" or "reject"
    note: Optional[str] = None


@app.post("/api/admin/cases/{case_id}/decision")
async def post_case_decision(case_id: str, body: CaseDecisionIn,
                             user: dict = Depends(require_admin)):
    """Admin reviews the case and decides to accept or reject the loan."""
    _require_case(case_id)
    if body.action not in ("accept", "reject"):
        raise HTTPException(status_code=400, detail="action must be 'accept' or 'reject'")
    
    reviewer = user["username"]
    store.record_case_review(case_id, body.action, reviewer, body.note)
    
    return {"status": "ok", "action": body.action}


@app.post("/api/cases/{case_id}/accept-auto-verified")
async def accept_auto_verified(case_id: str, user: dict = Depends(require_user)):
    _require_case(case_id)
    reviewer = user["username"]

    ev = await jobs.get_ready_case(case_id, api_key=user.get("api_key"))
    if ev is None:
        raise HTTPException(status_code=409,
                            detail="case is still being processed — try again "
                                   "in a moment")
    accepted: list[str] = []
    for it in ev["items"]:
        if it["decision"] is not None:
            continue
        if VerificationStatus(it["status"]) not in BULK_ACCEPTABLE:
            continue
        head = _evidence_head(it)
        store.record_decision(Decision(
            case_id=case_id, item_id=it["id"], action=ReviewAction.ACCEPT,
            reviewer=reviewer, created_at=Decision.now_iso(),
            note="bulk: accept all auto-verified",
            ai_status_at_decision=it["status"], ai_finding_at_decision=it["finding"],
            evidence_doc=head.get("doc_key"), evidence_page=head.get("page"),
            evidence_snippet=head.get("snippet"),
        ))
        accepted.append(it["id"])

    latest = store.latest_decision_per_item(case_id)
    reviewed = sum(1 for it in ev["items"] if latest.get(it["id"]) is not None)
    ev["summary"]["reviewed"] = reviewed
    ev["summary"]["open"] = ev["summary"]["total"] - reviewed
    return {"accepted": accepted, "summary": ev["summary"]}


@app.get("/api/cases/{case_id}/audit")
def get_audit(case_id: str, item_id: Optional[str] = None,
              user: dict = Depends(require_user)):
    _require_case(case_id)
    return {"history": store.history_for_case(case_id, item_id)}


# --- Whole-case AI review ---------------------------------------------------------
@app.post("/api/cases/{case_id}/case-review")
async def run_case_review(case_id: str, force: bool = False,
                          user: dict = Depends(require_user)):
    _require_case(case_id)
    # 2) Wait for normal evaluation to finish so we have extractions/decisions
    ev = await jobs.get_ready_case(case_id, api_key=user.get("api_key"))
    if ev is None:
        raise HTTPException(status_code=409, detail="Case is not fully processed yet.")

    review = await case_review.run_review(case_id, force=force, api_key=user.get("api_key"))
    latest = store.latest_decision_per_item(case_id)
    for obs in review.get("observations", []):
        obs["decision"] = latest.get("AI:" + obs.get("id", ""))
        obs["allowed_actions"] = [a.value for a in OBSERVATION_ACTIONS]
    return review


# --- Search / ask ------------------------------------------------------------------
@app.post("/api/cases/{case_id}/index")
async def build_search_index(case_id: str, force: bool = False,
                             user: dict = Depends(require_user)):
    """Build (or rebuild) the semantic search index for a case. Cheap if already
    built and force is false."""
    _require_case(case_id)
    return await indexing.build_index(case_id, force=force)


@app.get("/api/cases/{case_id}/search")
async def search_case(case_id: str, q: str = "", k: int = 8,
                      user: dict = Depends(require_user)):
    _require_case(case_id)
    if not q.strip():
        return {"results": [], "indexed": vectorstore.count(case_id)}
    return await indexing.search(case_id, q.strip(), k=max(1, min(k, 25)))


@app.post("/api/cases/{case_id}/ask")
async def ask_case(case_id: str, body: AskIn,
                   user: dict = Depends(require_user)):
    """Grounded Q&A: answer a natural-language question about the case using its
    retrieved passages + already-verified findings. Read-only; never mutates the
    verification logic."""
    _require_case(case_id)
    q = (body.question or "").strip()
    if not q:
        raise HTTPException(status_code=400, detail="question is required")
    return await assistant.ask(case_id, q, k=max(1, min(body.k, 12)))
