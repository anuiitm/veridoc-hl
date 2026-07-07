from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel
import json
import io
import pandas as pd

from hl_verifier.security import require_admin, require_maker, require_approver, require_applier
from hl_verifier.storage import admin_store
from hl_verifier.storage import store
from hl_verifier import config
from hl_verifier.pipeline import jobs
from hl_verifier.pipeline.evaluate import list_cases

GEMINI_AVAILABLE = False
_client = None
try:
    from google import genai
    from google.genai import types
    if config.GCP_PROJECT:
        _client = genai.Client(vertexai=True, project=config.GCP_PROJECT, location=config.GCP_LOCATION)
    else:
        _client = genai.Client(vertexai=True, location=config.GCP_LOCATION)
    GEMINI_AVAILABLE = True
except Exception:
    pass



admin_router = APIRouter(prefix="/api/admin", tags=["admin"])

class LoanTypeIn(BaseModel):
    id: str
    name: str
    icon: Optional[str] = None
    description: Optional[str] = None
    status: str

@admin_router.get("/loan-types")
def get_loan_types(user: dict = Depends(require_admin)):
    return {"loan_types": admin_store.get_loan_types()}

@admin_router.get("/loan-types/{loan_type_id}")
def get_loan_type(loan_type_id: str, user: dict = Depends(require_admin)):
    lt = admin_store.get_loan_type(loan_type_id)
    if not lt:
        raise HTTPException(status_code=404, detail="loan type not found")
    return {"loan_type": lt}

class AdminChecklistItem(BaseModel):
    id: Optional[str] = None
    section: str
    text: str
    mode: str
    source_doc: Optional[str] = None
    recon_docs: Optional[str] = None
    rule: Optional[str] = None
    condition: Optional[str] = None
    inner_mode: Optional[str] = None
    inner_rule: Optional[str] = None
    criteria: Optional[str] = None
    active: bool = True

class AdminChecklistSaveIn(BaseModel):
    items: List[AdminChecklistItem]

@admin_router.get("/loan-types/{loan_type_id}/checklist")
def get_admin_checklist(loan_type_id: str, user: dict = Depends(require_admin)):
    return {"items": admin_store.get_admin_checklist(loan_type_id)}

@admin_router.post("/loan-types/{loan_type_id}/checklist")
def save_admin_checklist(loan_type_id: str, body: AdminChecklistSaveIn, user: dict = Depends(require_maker)):
    items_dict = [item.dict() for item in body.items]
    admin_store.save_admin_checklist(loan_type_id, items_dict, user=user["username"])
    return {"ok": True, "message": "Draft saved successfully"}

@admin_router.post("/loan-types/{loan_type_id}/checklist/request-approval")
def request_approval(loan_type_id: str, user: dict = Depends(require_maker)):
    admin_store.update_draft_status(loan_type_id, "pending_approval")
    return {"ok": True, "message": "Approval requested"}

class ApproveIn(BaseModel):
    scheduled_time: Optional[str] = None

@admin_router.post("/loan-types/{loan_type_id}/checklist/approve")
def approve_checklist(loan_type_id: str, body: ApproveIn, user: dict = Depends(require_approver)):
    admin_store.update_draft_status(loan_type_id, "approved", body.scheduled_time)
    return {"ok": True, "message": "Checklist approved"}

@admin_router.post("/loan-types/{loan_type_id}/checklist/reject")
def reject_checklist(loan_type_id: str, user: dict = Depends(require_approver)):
    admin_store.update_draft_status(loan_type_id, "draft")
    return {"ok": True, "message": "Checklist rejected"}

@admin_router.post("/loan-types/{loan_type_id}/publish")
def publish_checklist(loan_type_id: str, user: dict = Depends(require_applier)):
    admin_store.publish_checklist(loan_type_id, published_by=user["username"])
    return {"ok": True, "message": "Checklist published successfully"}

@admin_router.get("/loan-types/{loan_type_id}/versions")
def get_checklist_versions(loan_type_id: str, user: dict = Depends(require_admin)):
    return {"versions": admin_store.get_checklist_versions(loan_type_id)}

from fastapi.responses import Response

@admin_router.get("/loan-types/{loan_type_id}/versions/{version}/csv")
def download_checklist_version_csv(loan_type_id: str, version: int, user: dict = Depends(require_admin)):
    versions = admin_store.get_checklist_versions(loan_type_id)
    target_v = next((v for v in versions if v["version"] == version), None)
    if not target_v:
        raise HTTPException(status_code=404, detail="Version not found")
        
    items = json.loads(target_v["snapshot_json"])
    df = pd.DataFrame(items)
    csv_text = df.to_csv(index=False)
    
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=checklist_{loan_type_id}_v{version}.csv"}
    )

class ExtractedChecklistPoint(BaseModel):
    section: str
    text: str
    mode: str
    criteria: str
    active: bool

class ExtractedPointsResponse(BaseModel):
    points: List[ExtractedChecklistPoint]

@admin_router.post("/loan-types/{loan_type_id}/upload-excel")
async def upload_excel(loan_type_id: str, file: UploadFile = File(...), user: dict = Depends(require_admin)):
    if not GEMINI_AVAILABLE:
        raise HTTPException(status_code=500, detail="Gemini AI is not available")
    
    contents = await file.read()
    try:
        if file.filename.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(contents))
        else:
            df = pd.read_excel(io.BytesIO(contents))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to read file: {e}")
        
    csv_text = df.to_csv(index=False)
    
    prompt = f"""
    You are an AI assistant that extracts loan checklist points from tabular data.
    Below is a CSV representation of an uploaded checklist for the '{loan_type_id}' loan type.
    Extract the documents needed, infer their sections (e.g. Identity, Income, Property, Legal, etc.),
    and generate a clear evaluation criteria for an AI to verify the document.
    'mode' should be one of: 'ai_check', 'manual', or 'none'. Set 'active' to true.
    
    CSV Data:
    {csv_text}
    """
    
    try:
        response = _client.models.generate_content(
            model=config.GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=ExtractedPointsResponse,
                temperature=0.2
            )
        )
        data = json.loads(response.text)
        
        # Compare with current points to create diff
        current = admin_store.get_admin_checklist(loan_type_id)
        
        diff_data = []
        for extracted_pt in data.get("points", []):
            match = next((pt for pt in current if pt["text"].lower().strip() == extracted_pt["text"].lower().strip()), None)
            if match:
                diff_data.append({
                    "point": extracted_pt["text"],
                    "current": match["text"],
                    "extracted": extracted_pt["text"],
                    "status": "unchanged" if match["criteria"] == extracted_pt["criteria"] else "modified"
                })
            else:
                diff_data.append({
                    "point": extracted_pt["text"],
                    "current": "-",
                    "extracted": extracted_pt["text"],
                    "status": "added"
                })
                
        for current_pt in current:
            match = next((pt for pt in data.get("points", []) if pt["text"].lower().strip() == current_pt["text"].lower().strip()), None)
            if not match:
                diff_data.append({
                    "point": current_pt["text"],
                    "current": current_pt["text"],
                    "extracted": "-",
                    "status": "removed"
                })

        return {"ok": True, "diff": diff_data, "raw_extracted": data.get("points", [])}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI Extraction failed: {e}")

@admin_router.get("/cases")
def get_admin_cases(user: dict = Depends(require_admin)):
    cases_result = []
    
    conn = store._connect()
    try:
        admin_reviews = conn.execute("SELECT case_id, action FROM case_reviews").fetchall()
        admin_status_map = {r["case_id"]: r["action"] for r in admin_reviews}
        
        user_decisions = conn.execute("SELECT case_id, action FROM decisions ORDER BY id DESC").fetchall()
        # Find if user has rejected any points
        user_rejected = {}
        for r in user_decisions:
            if r["case_id"] not in user_rejected:
                user_rejected[r["case_id"]] = False
            if r["action"] in ["reject", "query"]:
                user_rejected[r["case_id"]] = True
    finally:
        conn.close()

    for cid in list_cases():
        snap = jobs._snapshots.get(cid)
        user_status = "pending"
        if snap and "payload" in snap:
            user_status = snap["payload"].get("status", "pending")
            
        # If user explicitly rejected any points, mark user status as rejected for admin attention
        if user_rejected.get(cid):
            user_status = "rejected"
            
        cases_result.append({
            "id": cid,
            "user_status": user_status,
            "admin_status": admin_status_map.get(cid, "pending")
        })
    return {"cases": cases_result}

class AdminReviewIn(BaseModel):
    action: str  # "approve", "reject"
    note: str

@admin_router.post("/cases/{case_id}/review")
def admin_review_case(case_id: str, body: AdminReviewIn, user: dict = Depends(require_admin)):
    conn = store._connect()
    try:
        conn.execute(
            """
            INSERT INTO case_reviews (case_id, action, admin_reviewer, note, created_at)
            VALUES (?, ?, ?, ?, datetime('now', '+05:30'))
            """,
            (case_id, body.action, user["username"], body.note)
        )
        conn.commit()
    finally:
        conn.close()
    
    # Log the override
    admin_store.log_audit("loan_override", case_id, body.action, {"note": body.note}, user["username"])
    return {"ok": True, "message": f"Case marked as {body.action} by admin"}

@admin_router.get("/audit-logs")
def get_audit_logs(category: Optional[str] = None, user: dict = Depends(require_admin)):
    logs = admin_store.get_audit_logs(category)
    return {"logs": logs}

@admin_router.post("/loan-types/{loan_type_id}/checklist/seed")
def seed_checklist(loan_type_id: str, user: dict = Depends(require_admin)):
    from hl_verifier.checklist import CHECKLIST
    try:
        # Convert the hardcoded CHECKLIST to the dict format expected by admin_store
        items = []
        import json
        for it in CHECKLIST:
            items.append({
                "id": it.id,
                "section": it.section,
                "text": it.text,
                "mode": it.mode.value if hasattr(it.mode, 'value') else it.mode,
                "criteria": it.criteria,
                "source_doc": it.source_doc,
                "recon_docs": json.dumps(list(it.recon_docs)) if it.recon_docs else None,
                "rule": it.rule,
                "condition": it.condition,
                "inner_mode": it.inner_mode.value if hasattr(it.inner_mode, 'value') else it.inner_mode,
                "inner_rule": it.inner_rule
            })
        admin_store.save_admin_checklist(loan_type_id, items, user["username"])
        admin_store.log_audit("checklist", "system", "seed", {"note": f"Seeded builtin checklist for {loan_type_id}"}, user["username"])
        return {"ok": True, "message": "Checklist seeded with builtin defaults."}
    except Exception as e:
        raise HTTPException(500, f"Error seeding checklist: {str(e)}")

from hl_verifier.pipeline.checklist_gen import generate_checklist_from_policy

@admin_router.post("/loan-types/{loan_type_id}/upload-policy")
async def upload_policy(loan_type_id: str, file: UploadFile = File(...), user: dict = Depends(require_maker)):
    if not file.filename.endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Only PDF policy documents are supported")
    
    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Empty PDF file")
        
    try:
        api_key = user.get("api_key")
        points = await generate_checklist_from_policy(contents, api_key=api_key)
        
        # Compare with current points to create diff
        current = admin_store.get_admin_checklist(loan_type_id)
        
        diff_data = []
        for extracted_pt in points:
            match = next((pt for pt in current if pt["text"].lower().strip() == extracted_pt["text"].lower().strip()), None)
            if match:
                diff_data.append({
                    "point": extracted_pt["text"],
                    "current": match["text"],
                    "extracted": extracted_pt["text"],
                    "status": "unchanged" if match.get("criteria") == extracted_pt.get("criteria", "") else "modified"
                })
            else:
                diff_data.append({
                    "point": extracted_pt["text"],
                    "current": "-",
                    "extracted": extracted_pt["text"],
                    "status": "added"
                })
                
        for current_pt in current:
            match = next((pt for pt in points if pt["text"].lower().strip() == current_pt["text"].lower().strip()), None)
            if not match:
                diff_data.append({
                    "point": current_pt["text"],
                    "current": current_pt["text"],
                    "extracted": "-",
                    "status": "removed"
                })

        return {"ok": True, "diff": diff_data, "raw_extracted": points}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI Extraction failed: {e}")
