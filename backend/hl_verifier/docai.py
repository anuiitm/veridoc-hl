"""
Document AI OCR layer (optional, preferred when configured).

Division of labour once Document AI is available:

- Document AI does the OCR: it turns a scanned PDF into text with a
  per-token CONFIDENCE score and exact page geometry. It is a dedicated,
  deterministic OCR engine — same input, same output — and is billed cheaply
  per page. Its text becomes the transcript that powers search, AI-evaluated
  checkpoints and the whole-case review, replacing the Gemini "transcribe"
  call for those paths.
- Gemini keeps the UNDERSTANDING: field extraction stays multimodal (Gemini
  looks at the actual page images), because judgements like "is a signature
  visibly made", "is there a seal", "is this blank filled in" need vision —
  an OCR text layer cannot answer them.

Why this split is worth it:
  1. Transcript quality and stability go up on faint/skewed scans (better
     search hits, better grounding for the reasoning prompts).
  2. Each page carries an OCR confidence, which we surface so a genuinely
     unreadable page is flagged instead of silently mis-transcribed.
  3. Per-page cost drops versus long Gemini transcription calls.

Configuration (environment):
  HL_DOCAI_PROCESSOR   full resource name:
                       projects/<p>/locations/<l>/processors/<id>
  — or the parts —
  HL_DOCAI_PROJECT / HL_DOCAI_LOCATION / HL_DOCAI_PROCESSOR_ID
  (location defaults to "us"; create an OCR processor in the console first)

Failure model: this module NEVER raises to callers and the system runs
unchanged without it — extraction.transcribe_document tries Document AI first
and falls back to Gemini transcription on any error (including the online
page limit on very long documents).
"""
from __future__ import annotations

import os
from typing import Optional

DOCAI_AVAILABLE = False
_DOCAI_INIT_ERROR: Optional[str] = None
_client = None
_processor_name: Optional[str] = None

# Document AI online (synchronous) processing rejects very long documents
# (the limit is page-based and processor-dependent, ~15-30 pages). We do not
# implement GCS batch processing here (consistent with no-GCS staging), so
# long documents simply fall back to Gemini transcription.
try:
    from google.cloud import documentai

    _processor_name = os.environ.get("HL_DOCAI_PROCESSOR")
    if not _processor_name:
        _proj = os.environ.get("HL_DOCAI_PROJECT") \
            or os.environ.get("GCP_PROJECT") \
            or os.environ.get("GOOGLE_CLOUD_PROJECT")
        _loc = os.environ.get("HL_DOCAI_LOCATION", "us")
        _pid = os.environ.get("HL_DOCAI_PROCESSOR_ID")
        if _proj and _pid:
            _processor_name = f"projects/{_proj}/locations/{_loc}/processors/{_pid}"
    if _processor_name:
        _loc_part = _processor_name.split("/locations/")[1].split("/")[0]
        _client = documentai.DocumentProcessorServiceClient(
            client_options={"api_endpoint": f"{_loc_part}-documentai.googleapis.com"})
        DOCAI_AVAILABLE = True
    else:
        _DOCAI_INIT_ERROR = ("no processor configured (set HL_DOCAI_PROCESSOR "
                             "or HL_DOCAI_PROJECT + HL_DOCAI_PROCESSOR_ID)")
except Exception as exc:  # broad on purpose: any import/init issue -> degrade
    _DOCAI_INIT_ERROR = f"{type(exc).__name__}: {exc}"


def _anchor_text(full_text: str, layout) -> str:
    """Materialise a layout's text from its text_anchor segments."""
    out = []
    try:
        for seg in layout.text_anchor.text_segments:
            start = int(seg.start_index) if seg.start_index else 0
            out.append(full_text[start:int(seg.end_index)])
    except Exception:
        return ""
    return "".join(out)


def ocr_pdf_sync(pdf_bytes: bytes) -> tuple[str, Optional[float], Optional[str]]:
    """OCR one PDF. Returns (text_with_page_markers, mean_page_confidence,
    error). On any failure returns ("", None, reason) — the caller falls back
    to Gemini transcription. The text format matches the Gemini transcript
    ('=== PAGE n ===' before each page) so every downstream consumer — search
    indexing, AI checkpoints, whole-case review — works unchanged."""
    if not DOCAI_AVAILABLE:
        return "", None, _DOCAI_INIT_ERROR or "Document AI unavailable"
    try:
        request = documentai.ProcessRequest(
            name=_processor_name,
            raw_document=documentai.RawDocument(
                content=pdf_bytes, mime_type="application/pdf"),
        )
        doc = _client.process_document(request=request).document
        full = doc.text or ""
        parts: list[str] = []
        confs: list[float] = []
        for i, page in enumerate(doc.pages, 1):
            page_no = getattr(page, "page_number", 0) or i
            text = _anchor_text(full, page.layout).strip()
            parts.append(f"=== PAGE {page_no} ===\n{text}")
            try:
                c = float(page.layout.confidence)
                if c > 0:
                    confs.append(c)
            except Exception:
                pass
        if not parts:
            return "", None, "Document AI returned no pages"
        mean_conf = (sum(confs) / len(confs)) if confs else None
        return "\n".join(parts), mean_conf, None
    except Exception as exc:
        return "", None, f"{type(exc).__name__}: {exc}"
