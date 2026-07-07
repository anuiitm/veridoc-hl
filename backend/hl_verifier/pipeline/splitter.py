"""
Combined-PDF splitting & classification — no naming convention required.

A real loan file often arrives as ONE scanned PDF (or two or three) holding
every document back to back — sanction letter, legal report, agreement,
affidavit — under an arbitrary filename. This module turns that into the
per-document files the rest of the pipeline expects, maker-checker style:

1. propose_split()  — Gemini reads the whole PDF and PROPOSES the boundaries:
   which pages belong to which document type, quoting the heading it saw on
   each start page as evidence. Cached by content hash. Nothing changes on
   disk — the AI only proposes.
2. apply_split()    — after a human confirms/corrects the boundaries in the
   console, the file is physically split with PyPDF2 into per-document PDFs
   named by type, and the ORIGINAL is kept (moved to _originals/ inside the
   case folder, next to an audit JSON of who applied which plan and when).

Degradation: without Gemini, propose returns an empty plan + an error and the
checker defines the boundaries manually in the same UI; without PyPDF2, apply
refuses loudly instead of corrupting anything.
"""
from __future__ import annotations

import asyncio
import datetime as dt

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
import hashlib
import json
import shutil
from pathlib import Path
from typing import Optional

from hl_verifier import config
from hl_verifier import extraction

SPLIT_AVAILABLE = False
_SPLIT_ERROR: Optional[str] = None
try:
    from PyPDF2 import PdfReader, PdfWriter  # 3.x API
    SPLIT_AVAILABLE = True
except Exception as _exc:  # pragma: no cover - environment dependent
    try:
        from pypdf import PdfReader, PdfWriter  # renamed successor, same API
        SPLIT_AVAILABLE = True
    except Exception:
        _SPLIT_ERROR = f"PyPDF2/pypdf not importable ({type(_exc).__name__}: {_exc})"

ORIGINALS_DIR = "_originals"
MAX_SEGMENTS = 30


# --- path safety ---------------------------------------------------------------
def _case_dir(case_id: str) -> Path:
    return (config.DATA_DIR / case_id).resolve()

def safe_case_file(case_id: str, filename: str) -> Path:
    """Resolve a filename to an existing PDF directly inside the case folder.
    Raises rather than ever touching anything outside it."""
    if not filename or "/" in filename or "\\" in filename or filename.startswith("."):
        raise ValueError("invalid filename")
    d = _case_dir(case_id)
    p = (d / filename).resolve()
    try:
        contained = p.is_relative_to(d)
    except AttributeError:  # Python < 3.9
        contained = str(p).startswith(str(d))
    if not contained or not p.is_file() or p.suffix.lower() != ".pdf":
        raise FileNotFoundError(f"'{filename}' is not a PDF in this case")
    return p


def page_count(path: Path) -> Optional[int]:
    if not SPLIT_AVAILABLE:
        return None
    try:
        return len(PdfReader(str(path)).pages)
    except Exception:
        return None


# --- proposal (AI proposes, nothing changes on disk) -----------------------------
def _plan_cache_path(file_hash: str) -> Path:
    return config.CACHE_DIR / f"split_{file_hash}.json"


def _split_prompt() -> str:
    catalog = "\n".join(f"- {k}: {config.DOC_LABELS.get(k, k)}"
                        for k in config.DOC_KEYS)
    return (
        "This is ONE scanned PDF from an Indian home-loan disbursement file. "
        "It may contain SEVERAL distinct documents bound together back to "
        "back, or just one. Identify each document and the exact page range "
        "it occupies.\n\n"
        "Known document types:\n" + catalog + "\n\n"
        "Rules:\n"
        "- Go through the file in order; page ranges must not overlap.\n"
        "- A new document usually starts at a letterhead, a title/report "
        "heading, or a form header; annexures and continuation pages belong "
        "to the document they follow.\n"
        "- Use doc_type \"other\" for pages that match none of the types "
        "(cover pages, blank separators, unrelated material).\n"
        "- For each segment, QUOTE the heading text on its first page as "
        "evidence — the reviewer will verify your boundaries against it.\n\n"
        "Respond ONLY as JSON:\n"
        "{\"segments\": [{\"doc_type\": <a key above, or \"other\">, "
        "\"start_page\": <int, 1-based>, \"end_page\": <int, inclusive>, "
        "\"title\": <short label>, \"evidence\": <quoted heading from the "
        "start page>, \"confidence\": \"high\"|\"medium\"|\"low\"}]}"
    )


def _sanitise_segments(raw, n_pages: Optional[int]) -> list[dict]:
    """Normalise the model's segment list: valid types, ordered, non-negative
    ranges clamped to the page count, overlaps trimmed in order. The human
    corrects the rest in the UI."""
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for s in raw[:MAX_SEGMENTS]:
        if not isinstance(s, dict):
            continue
        t = str(s.get("doc_type", "other")).strip().lower()
        if t not in config.DOC_KEYS:
            t = "other"
        try:
            a = int(s.get("start_page"))
            b = int(s.get("end_page"))
        except (TypeError, ValueError):
            continue
        if n_pages:
            a = max(1, min(a, n_pages))
            b = max(1, min(b, n_pages))
        if a < 1 or b < a:
            continue
        conf = str(s.get("confidence", "low")).strip().lower()
        if conf not in ("high", "medium", "low"):
            conf = "low"
        out.append({"doc_type": t, "start": a, "end": b,
                    "title": str(s.get("title", ""))[:80],
                    "evidence": str(s.get("evidence", ""))[:200],
                    "confidence": conf})
    out.sort(key=lambda x: (x["start"], x["end"]))
    fixed: list[dict] = []
    prev_end = 0
    for s in out:
        if s["start"] <= prev_end:
            s["start"] = prev_end + 1
        if s["start"] > s["end"]:
            continue
        fixed.append(s)
        prev_end = s["end"]
    return fixed


async def propose_split(case_id: str, filename: str, force: bool = False) -> dict:
    """Return {filename, pages, segments[], generated_at, error?}. Never raises
    for AI-side problems — an unusable proposal degrades to an empty plan with
    an error message, and the checker defines the boundaries manually."""
    path = safe_case_file(case_id, filename)
    data = path.read_bytes()
    file_hash = hashlib.sha256(data).hexdigest()
    cp = _plan_cache_path(file_hash)
    if not force and cp.exists():
        try:
            plan = json.loads(cp.read_text(encoding="utf-8"))
            plan["cached"] = True
            return plan
        except Exception:
            pass
    plan: dict = {"filename": filename, "pages": page_count(path),
                  "segments": [],
                  "generated_at": dt.datetime.now(IST).isoformat()}
    if len(data) > config.INLINE_MAX_BYTES:
        plan["error"] = ("file too large to analyse inline — define the "
                         "boundaries manually")
        return plan
    if not extraction.GEMINI_AVAILABLE:
        plan["error"] = "Gemini unavailable — define the boundaries manually"
        return plan
    try:
        raw = await asyncio.to_thread(extraction._call_gemini_sync, data,
                                      _split_prompt())
        obj = extraction._coerce_json(raw) or {}
    except Exception as exc:
        plan["error"] = (f"AI analysis failed ({type(exc).__name__}) — "
                         f"define the boundaries manually")
        return plan
    plan["segments"] = _sanitise_segments(obj.get("segments"), plan["pages"])
    if not plan["segments"]:
        plan["error"] = ("AI could not identify document boundaries — define "
                         "them manually")
        return plan
    try:
        config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cp.write_text(json.dumps(plan, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    except Exception:
        pass  # caching is best-effort
    return plan


# --- apply (human-verified boundaries become real files) --------------------------
def apply_split(case_id: str, filename: str, segments: list[dict],
                reviewer: str) -> dict:
    """Physically split `filename` into one PDF per segment (named by document
    type), move the original to _originals/ and write an audit JSON. `segments`
    is the HUMAN-CONFIRMED plan: [{doc_type, start, end}] with doc_type in
    config.DOC_KEYS (send only the rows worth keeping; 'other' rows are not
    accepted). Raises ValueError on a bad plan, RuntimeError without PyPDF2."""
    if not SPLIT_AVAILABLE:
        raise RuntimeError("PDF splitting requires PyPDF2, which is not "
                           "importable here: " + str(_SPLIT_ERROR))
    path = safe_case_file(case_id, filename)
    try:
        reader = PdfReader(str(path))
        n = len(reader.pages)
    except Exception as exc:
        raise ValueError(f"could not read the PDF ({type(exc).__name__}: {exc})")

    segs: list[dict] = []
    for s in segments:
        t = str(s.get("doc_type", "")).strip()
        if t not in config.DOC_KEYS:
            raise ValueError(f"'{t}' is not a document type — remove or "
                             f"reassign that row before applying")
        try:
            a, b = int(s.get("start")), int(s.get("end"))
        except (TypeError, ValueError):
            raise ValueError("page numbers must be whole numbers")
        if not (1 <= a <= b <= n):
            raise ValueError(f"pages {a}–{b} out of range (file has {n} pages)")
        segs.append({"doc_type": t, "start": a, "end": b})
    if not segs:
        raise ValueError("no segments to apply")
    segs.sort(key=lambda x: x["start"])
    for i in range(1, len(segs)):
        if segs[i]["start"] <= segs[i - 1]["end"]:
            raise ValueError(f"segments overlap at page {segs[i]['start']}")

    d = _case_dir(case_id)
    existing_pdfs = [p for p in d.iterdir()
                     if p.is_file() and p.suffix.lower() == ".pdf"]
    # The original moves out, the segments move in.
    if len(existing_pdfs) - 1 + len(segs) > config.MAX_DOCS_PER_CASE:
        raise ValueError("applying this split would exceed the per-case "
                         f"document cap ({config.MAX_DOCS_PER_CASE})")

    taken = {p.stem for p in existing_pdfs}
    created: list[dict] = []
    for s in segs:
        doc_id = s["doc_type"]
        if doc_id in taken:
            k = 2
            while f"{s['doc_type']}__{k}" in taken:
                k += 1
            doc_id = f"{s['doc_type']}__{k}"
        taken.add(doc_id)
        writer = PdfWriter()
        for p in range(s["start"] - 1, s["end"]):
            writer.add_page(reader.pages[p])
        with open(d / f"{doc_id}.pdf", "wb") as fh:
            writer.write(fh)
        created.append({"doc_id": doc_id, "doc_type": s["doc_type"],
                        "start": s["start"], "end": s["end"]})

    # Keep the original + an audit record of who split it, how, and when.
    odir = d / ORIGINALS_DIR
    odir.mkdir(exist_ok=True)
    target = odir / filename
    if target.exists():
        stamp = dt.datetime.now().strftime("%Y%m%d%H%M%S")
        target = odir / f"{path.stem}_{stamp}.pdf"
    shutil.move(str(path), str(target))
    audit = {"source": filename, "applied_by": reviewer,
             "applied_at": dt.datetime.now(IST).isoformat(),
             "pages": n, "segments": segs, "created": created,
             "original_kept_at": f"{ORIGINALS_DIR}/{target.name}"}
    try:
        (odir / f"{target.stem}.split.json").write_text(
            json.dumps(audit, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass  # audit file is best-effort; the split itself already succeeded
    return {"created": created,
            "original_kept_at": f"{ORIGINALS_DIR}/{target.name}"}
