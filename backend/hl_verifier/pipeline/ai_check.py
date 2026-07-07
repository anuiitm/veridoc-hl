"""
AI-evaluated checkpoints (mode = ai_check).

This is what makes the checklist truly dynamic: when an authorised user adds a
new checkpoint through the UI, nobody writes Python for it. Instead the
checkpoint's own wording + pass/fail criteria are handed to Gemini together
with everything we already know about the named documents (the structured
extraction AND the cached OCR transcript), and Gemini must answer with a
verdict grounded in quoted evidence. The maker-checker contract is unchanged:
the AI proposes (verified / exception / cannot determine -> manual review) and
the human adjudicates the line exactly like any other.

Grounding rules mirror the rest of the system:
- the model may use ONLY the supplied document content, never outside knowledge;
- every verdict must cite document + page + verbatim snippet;
- if the documents do not contain enough to decide, it must say so, which
  routes the line to a human instead of guessing.

Results are cached on disk keyed by (checkpoint text+criteria, document content
hashes), so re-opening a case is free and editing the checkpoint re-evaluates.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Optional

from hl_verifier import config
from hl_verifier import extraction
from hl_verifier.checklist import ChecklistItem
from hl_verifier.models import VerificationStatus

# Cap how much OCR text per document goes into the prompt. Gemini's context is
# large; this cap is about cost and focus, not a hard technical limit.
TRANSCRIPT_CHARS_PER_DOC = 2000

_PROMPT = (
    "You are a verification checkpoint runner inside an Indian home-loan "
    "document review system. A reviewer defined this checkpoint:\n\n"
    "CHECKPOINT: {text}\n"
    "PASS/FAIL CRITERIA: {criteria}\n\n"
    "Below is the content of the case documents this checkpoint applies to — "
    "structured fields already extracted (with page numbers) and the raw "
    "transcribed text of each document. Decide whether the checkpoint PASSES.\n\n"
    "Rules:\n"
    "- Use ONLY the supplied content. Never use outside knowledge or guess.\n"
    "- CRITICAL RULE: If a requested value or claim is not explicitly stated in the document, "
    "you MUST answer cannot_determine. Do not infer, calculate, deduce, or hallucinate values "
    "that are not physically present in the text.\n"
    "- Cite evidence: for every claim give the document key, the 1-based page "
    "number (from '=== PAGE n ===' markers or the field's page), and a short "
    "verbatim snippet (under 20 words).\n"
    "- If the content is insufficient or ambiguous, answer cannot_determine — "
    "a human will look. Never invent a pass.\n\n"
    "Respond ONLY as JSON (no markdown fences):\n"
    "{{\"reasoning\": \"Step-by-step logic detailing exactly where you looked and what you found before deciding.\",\n"
    "  \"result\": \"pass\" | \"fail\" | \"cannot_determine\",\n"
    "  \"finding\": <one or two factual sentences explaining the verdict>,\n"
    "  \"confidence\": \"high\" | \"medium\" | \"low\",\n"
    "  \"evidence\": [{{\"doc_key\": <key>, \"page\": <int or null>, "
    "\"snippet\": <verbatim quote>}}]}}\n\n"
    "DOCUMENT CONTENT:\n{context}"
)


def _cache_path(key: str) -> Path:
    return config.CACHE_DIR / f"aicheck_{key}.json"


def _cache_key(item: ChecklistItem, doc_hashes: list[str]) -> str:
    h = hashlib.sha256()
    h.update((item.text or "").encode("utf-8"))
    h.update(b"\x00")
    h.update((item.criteria or "").encode("utf-8"))
    for dh in sorted(doc_hashes):
        h.update(b"\x00")
        h.update(dh.encode("ascii"))
    return h.hexdigest()


def _fields_block(doc_type: str, de: "extraction.DocumentExtraction") -> str:
    lines = []
    for name, ef in de.fields.items():
        if ef.value is None:
            continue
        page = f" (p.{ef.page})" if ef.page else ""
        lines.append(f"  - {name}: {ef.value}{page}")
    return "\n".join(lines) if lines else "  (no structured fields extracted)"


async def _transcript_for(doc_id: str, path: Path, sem: asyncio.Semaphore, api_key: Optional[str] = None) -> str:
    """Cached transcript if present (the search indexer writes it); otherwise
    transcribe now. Returns '' when unavailable — the check then leans on the
    structured fields alone."""
    try:
        pdf_bytes = path.read_bytes()
    except Exception:
        return ""
    if not pdf_bytes or len(pdf_bytes) > config.INLINE_MAX_BYTES:
        return ""
    file_hash = hashlib.sha256(pdf_bytes).hexdigest()
    cached = extraction._transcript_cache_path(file_hash)
    if cached.exists():
        try:
            return cached.read_text(encoding="utf-8")
        except Exception:
            pass
    text, _err = await extraction.transcribe_document(doc_id, path, sem, api_key=api_key)
    return text or ""


async def evaluate_ai_item(item: ChecklistItem,
                           id_to_path: dict[str, Path],
                           ext: dict[str, "extraction.DocumentExtraction"],
                           api_key: Optional[str] = None) -> dict:
    """Evaluate one ai_check checkpoint. Returns
    {status, finding, confidence, evidence} — same shape the other evaluator
    branches produce. Never raises."""
    wanted = list(item.recon_docs or ())
    # Physical documents of the wanted types that are actually in the case.
    doc_ids = [d for d in id_to_path
               if extraction.doc_type_of(d) in wanted]
    if not doc_ids:
        return {
            "status": VerificationStatus.DOCUMENT_MISSING,
            "finding": ("None of the documents this checkpoint reads "
                        f"({', '.join(wanted) or 'none named'}) are in the file set."),
            "confidence": "high",
            "evidence": [],
        }

    # Content hashes for the cache key (and to detect replaced files).
    doc_hashes: list[str] = []
    for d in doc_ids:
        try:
            doc_hashes.append(
                hashlib.sha256(id_to_path[d].read_bytes()).hexdigest())
        except Exception:
            doc_hashes.append(f"unreadable:{d}")

    key = _cache_key(item, doc_hashes)
    cp = _cache_path(key)
    if cp.exists():
        try:
            cached = json.loads(cp.read_text(encoding="utf-8"))
            cached["status"] = VerificationStatus(cached["status"])
            return cached
        except Exception:
            pass  # corrupt cache -> re-run

    if not extraction.GEMINI_AVAILABLE:
        return {
            "status": VerificationStatus.MANUAL_REVIEW,
            "finding": (f"AI evaluation unavailable "
                        f"({extraction._GEMINI_INIT_ERROR}); verify manually."),
            "confidence": "low",
            "evidence": [],
        }

    # Build the grounded context: structured fields per type + transcripts per
    # physical document.
    sem = asyncio.Semaphore(config.MAX_CONCURRENCY)
    transcripts = await asyncio.gather(
        *[_transcript_for(d, id_to_path[d], sem, api_key) for d in doc_ids])
    blocks: list[str] = []
    for t in wanted:
        de = ext.get(t)
        if de is not None and de.ok:
            blocks.append(f"[{t}] extracted fields:\n{_fields_block(t, de)}")
    for d, txt in zip(doc_ids, transcripts):
        if txt:
            blocks.append(f"[{d}] transcript (may be truncated):\n"
                          + txt[:TRANSCRIPT_CHARS_PER_DOC])
    if not blocks:
        return {
            "status": VerificationStatus.MANUAL_REVIEW,
            "finding": "Documents present but no readable content was available "
                       "to the AI; verify manually.",
            "confidence": "low",
            "evidence": [],
        }

    prompt = _PROMPT.format(
        text=item.text,
        criteria=item.criteria or "Use the checkpoint wording itself as the "
                                  "criterion; pass only on clear evidence.",
        context="\n\n".join(blocks),
    )

    last_err = "unknown error"
    for attempt in range(config.GEMINI_MAX_RETRIES + 1):
        try:
            raw = await asyncio.wait_for(
                asyncio.to_thread(extraction._gen, [prompt], True, api_key),
                timeout=config.GEMINI_TIMEOUT_S,
            )
            obj = extraction._coerce_json(raw)
            if obj is None:
                last_err = "model did not return parseable JSON"
            else:
                result = _pack_result(obj, doc_ids)
                try:
                    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
                    to_store = dict(result)
                    to_store["status"] = result["status"].value
                    cp.write_text(json.dumps(to_store, ensure_ascii=False),
                                  encoding="utf-8")
                except Exception:
                    pass
                return result
        except asyncio.TimeoutError:
            last_err = f"timeout after {config.GEMINI_TIMEOUT_S}s"
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
        if attempt < config.GEMINI_MAX_RETRIES:
            await asyncio.sleep(1.5 * (attempt + 1))

    return {
        "status": VerificationStatus.MANUAL_REVIEW,
        "finding": f"AI evaluation failed ({last_err}); verify manually.",
        "confidence": "low",
        "evidence": [],
    }


def _pack_result(obj: dict, valid_doc_ids: list[str]) -> dict:
    result = str(obj.get("result", "")).strip().lower()
    finding = str(obj.get("finding", "")).strip()[:600]
    conf = str(obj.get("confidence", "low")).strip().lower()
    if conf not in ("low", "medium", "high"):
        conf = "low"
    evidence: list[dict] = []
    valid = set(valid_doc_ids) | {extraction.doc_type_of(d) for d in valid_doc_ids}
    for e in (obj.get("evidence") or [])[:6]:
        if not isinstance(e, dict):
            continue
        dk = str(e.get("doc_key", "")).strip()
        if dk not in valid:   # never cite a document that isn't in the case
            continue
        page = e.get("page")
        if not isinstance(page, int) or page < 1:
            page = None
        evidence.append({"doc_key": dk, "page": page,
                         "snippet": str(e.get("snippet", ""))[:300]})
    if result == "pass":
        status = VerificationStatus.VERIFIED
        finding = finding or "Checkpoint satisfied per the cited evidence."
    elif result == "fail":
        status = VerificationStatus.EXCEPTION
        finding = finding or "Checkpoint failed per the cited evidence."
    else:
        status = VerificationStatus.MANUAL_REVIEW
        finding = finding or "The AI could not determine this from the documents."
        conf = "low"
    # An AI pass with no usable citation is not trustworthy enough to
    # auto-verify — force the human look instead.
    if status == VerificationStatus.VERIFIED and not evidence:
        status = VerificationStatus.MANUAL_REVIEW
        finding += " (No citable evidence returned; confirm manually.)"
        conf = "low"
    return {"status": status, "finding": finding, "confidence": conf,
            "evidence": evidence}
