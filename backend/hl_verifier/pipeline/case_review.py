"""
Whole-case AI review — cross-document, common-sense reasoning.

The checklist verifies individual checkpoints; this module reasons over the
WHOLE case the way a suspicious senior credit auditor would. It reads
everything at once — every extracted field, every checklist finding, and the
transcribed text of every document — and asks Gemini for observations that no
single checkpoint would catch: date sequences that make no sense, amounts that
do not hang together, identity details that almost-but-not-quite match, the
same phone number appearing on supposedly independent reports, a valuation
that looks tailored to the loan, and so on.

The maker-checker contract is preserved exactly:
- The AI only PROPOSES observations, each with severity, plain-language
  reasoning, and cited evidence (document + page + verbatim snippet).
- The checker adjudicates each observation (confirm issue / dismiss / raise
  query) and that adjudication lands in the same append-only decision store as
  every checklist line (item ids are "AI:<obs_id>").

The result is cached per case, keyed by the document content + checklist
version, so it is computed once per file-set and is free to re-open. A checker
can force a re-run from the UI.

The same call also produces the case NARRATIVE — the 3–5 sentence "what is
this case" paragraph the console shows at the top so a checker orients before
diving into lines.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timezone, timedelta

IST = timezone(timedelta(hours=5, minutes=30))
from pathlib import Path
from typing import Optional

from hl_verifier import config
from hl_verifier import extraction
from hl_verifier.pipeline.ai_check import TRANSCRIPT_CHARS_PER_DOC, _transcript_for
from hl_verifier.storage import checklist_store

SEVERITIES = ("high", "medium", "low")
CATEGORIES = ("identity", "property", "financial", "dates", "documents", "other")
MAX_OBSERVATIONS = 12

_PROMPT = (
    "You are a senior credit auditor at an Indian NBFC doing a pre-disbursement "
    "fraud and sanity review of ONE home-loan case. Individual checkpoint "
    "verification already ran (its findings are included below). Your job is "
    "the judgement a checklist cannot encode: reason across ALL the documents "
    "together and surface anything a careful, suspicious human would question.\n\n"
    "Think about (non-exhaustive):\n"
    "- Chronology: do the dates make sense in sequence (valuation/legal before "
    "sanction, sanction before disbursement request, insurance covering the "
    "loan)? Any document dated after the action it should precede?\n"
    "- Money: do sanctioned amount, requested amount, valuation, insurance and "
    "fees hang together? Implausibly convenient valuations (exactly matching "
    "or barely covering the loan), round-number patterns, mismatched figures "
    "in words vs digits.\n"
    "- Identity: names, relatives, signatories across documents — near-matches "
    "that could be different people, a co-applicant appearing on some documents "
    "but missing where they should sign, the same third party (valuer, "
    "advocate, verifier) appearing in roles that should be independent, shared "
    "phone numbers/addresses across supposedly unrelated parties.\n"
    "- Property: does every document describe the same property (survey number, "
    "boundaries, extent, address)? Extent/area inconsistencies. \n"
    "- Documents: anything internally contradictory, boilerplate that was not "
    "filled in, suspiciously identical wording across independent reports, "
    "missing pages implied by the text.\n"
    "- End use & profile: does the declared purpose fit the documents?\n\n"
    "Rules:\n"
    "- Use ONLY the supplied content. No outside knowledge, no guessing.\n"
    "- CRITICAL RULE: If a requested value or claim is not explicitly stated in the document, "
    "do NOT infer, calculate, deduce, or hallucinate values that are not physically present in the text. "
    "Do not hallucinate missing documents as an anomaly; only flag issues with the documents that ARE provided.\n"
    "- CRITICAL RULE: Ensure all uploaded documents belong to the SAME loan. Extract the 'Loan Application Number' "
    "(or equivalent unique identifier) from every document where it appears. If you find documents with conflicting "
    "loan numbers in the case, flag this as a HIGH severity anomaly in the 'documents' category.\n"
    "- EVERY observation must cite evidence: document key, 1-based page (from "
    "'=== PAGE n ===' markers or a field's page), and a verbatim snippet "
    "(under 20 words). No citation, no observation.\n"
    "- Calibrate severity: high = would stop disbursement if true; medium = "
    "needs explanation before disbursement; low = worth a note.\n"
    "- Do NOT re-state what the checklist already flagged (its findings are "
    "below) unless you add a genuinely new cross-document angle.\n"
    "- If the case is clean, return an empty observations list — do not invent "
    "problems.\n"
    "- Also write 'narrative': 3-5 plain sentences a checker reads FIRST to "
    "understand the case: who the applicant (and co-applicant) is, what product "
    "and amount, which property, the declared purpose, and the overall shape of "
    "the file. Purely factual, no verdicts.\n\n"
    "Respond ONLY as JSON (no markdown fences):\n"
    "{\"narrative\": <string>,\n"
    " \"observations\": [\n"
    "   {\"severity\": \"high\" | \"medium\" | \"low\",\n"
    "    \"category\": \"identity\" | \"property\" | \"financial\" | \"dates\" | \"documents\" | \"other\",\n"
    "    \"finding\": <the concern, 1-2 sentences>,\n"
    "    \"basis\": <EXTREMELY STRICT EXPLANATION quoting the exact text/page that proves this>,\n"
    "    \"evidence\": [{\"doc_key\": <key>, \"page\": <int or null>, \"snippet\": <verbatim>}],\n"
    "    \"recommendation\": <one sentence: what the checker should do>\n"
    "  }]}\n\n"
    "CASE CONTENT:\n{context}"
)


def _now() -> str:
    return datetime.now(IST).isoformat()


def _cache_path(case_id: str) -> Path:
    return config.CACHE_DIR / f"casereview_{case_id}.json"


def case_fingerprint(id_to_path: dict[str, Path]) -> str:
    """Identity of the review inputs: the document CONTENTS plus the checklist
    version (findings feed the dossier). Same fingerprint => same review."""
    h = hashlib.sha256()
    for doc_id in sorted(id_to_path):
        h.update(doc_id.encode("utf-8"))
        h.update(b"\x00")
        try:
            h.update(hashlib.sha256(id_to_path[doc_id].read_bytes()).digest())
        except Exception:
            h.update(b"unreadable")
        h.update(b"\x01")
    h.update(str(checklist_store.version()).encode("ascii"))
    return h.hexdigest()


# stat-memoised content fingerprints, so GETs stay cheap: hashing every PDF on
# every request would defeat the fast path. case_id -> (stat_signature, fp)
_fp_memo: dict[str, tuple[str, str]] = {}


def _stat_signature(id_to_path: dict[str, Path]) -> str:
    parts = [f"clv={checklist_store.version()}"]
    for doc_id in sorted(id_to_path):
        try:
            st = id_to_path[doc_id].stat()
            parts.append(f"{doc_id}:{st.st_size}:{st.st_mtime_ns}")
        except OSError:
            parts.append(f"{doc_id}:unstattable")
    return "|".join(parts)


def current_fingerprint(case_id: str) -> str:
    """Content fingerprint, recomputed only when a file's size/mtime (or the
    checklist version) changed since we last hashed the bytes."""
    from hl_verifier.pipeline.evaluate import discover_documents

    id_to_path, _ = discover_documents(case_id)
    sig = _stat_signature(id_to_path)
    memo = _fp_memo.get(case_id)
    if memo is not None and memo[0] == sig:
        return memo[1]
    fp = case_fingerprint(id_to_path)
    _fp_memo[case_id] = (sig, fp)
    return fp


def read_cached(case_id: str, fingerprint: str) -> Optional[dict]:
    """The stored review, but only if it was computed from the same documents
    and checklist version (a stale review is worse than none)."""
    p = _cache_path(case_id)
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("fingerprint") != fingerprint:
            return None
        return d
    except Exception:
        return None


def find_observation(case_id: str, obs_id: str) -> Optional[dict]:
    """Look an observation up in the stored review (any fingerprint — a
    decision may arrive moments after a re-upload)."""
    p = _cache_path(case_id)
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    for o in d.get("observations", []):
        if o.get("id") == obs_id:
            return o
    return None


def _obs_id(title: str, category: str) -> str:
    """Stable id per observation content, so a re-run that finds the same issue
    keeps the checker's earlier adjudication attached to it."""
    return "O" + hashlib.sha1(
        (category + "|" + title).encode("utf-8")).hexdigest()[:8]


def _fields_block(doc_type: str, de) -> list[str]:
    lines = []
    for name, ef in de.fields.items():
        if ef.value is None or name == "conditions":
            continue
        page = f" (p.{ef.page})" if ef.page else ""
        lines.append(f"  {doc_type}.{name} = {ef.value}{page}")
    return lines


async def _build_context(case_id: str, api_key: Optional[str] = None) -> tuple[str, dict]:
    """Assemble the dossier: summary fields, checklist findings, and per-doc
    transcripts. Returns (context_text, id_to_path). Import of evaluate is
    local to avoid a module cycle."""
    from hl_verifier.pipeline.evaluate import (discover_documents,
                                               evaluate_case)

    id_to_path, _unknown = discover_documents(case_id)
    ev = await evaluate_case(case_id)

    blocks: list[str] = []

    # 1. Structured fields, straight from the merged extractions the payload
    #    carries per item is lossy; re-extract cheaply from cache instead.
    raw = await extraction.extract_documents(id_to_path, use_cache=True, api_key=api_key)
    by_type: dict[str, list] = {}
    for doc_id, de in raw.items():
        if de.ok:
            by_type.setdefault(extraction.doc_type_of(doc_id), []).append(de)
    field_lines: list[str] = []
    for t in sorted(by_type):
        merged = extraction.merge_extractions(t, by_type[t])
        field_lines.extend(_fields_block(t, merged))
    if field_lines:
        blocks.append("EXTRACTED FIELDS (value, source page):\n"
                      + "\n".join(field_lines))

    # 2. What the checklist already concluded (so the model adds, not repeats).
    finding_lines = []
    for it in ev.get("items", []):
        if it.get("finding"):
            finding_lines.append(
                f"  [{it['id']} · {it['status']}] {it['text']}: {it['finding']}")
    if finding_lines:
        blocks.append("CHECKLIST FINDINGS (already shown to the checker):\n"
                      + "\n".join(finding_lines))

    missing = ev.get("documents_missing") or []
    if missing:
        blocks.append("DOCUMENTS NOT IN FILE SET: " + ", ".join(missing))

    # 3. Full document text (capped per document).
    sem = asyncio.Semaphore(config.MAX_CONCURRENCY)
    doc_ids = sorted(id_to_path)
    transcripts = await asyncio.gather(
        *[_transcript_for(d, id_to_path[d], sem, api_key=api_key) for d in doc_ids])
    for d, txt in zip(doc_ids, transcripts):
        if txt:
            blocks.append(f"DOCUMENT [{d}] transcript (may be truncated):\n"
                          + txt[:TRANSCRIPT_CHARS_PER_DOC])

    return "\n\n".join(blocks), id_to_path


def _sanitise(obj: dict, valid_docs: set[str]) -> dict:
    narrative = str(obj.get("narrative", "")).strip()[:1500]
    out: list[dict] = []
    for o in (obj.get("observations") or [])[:MAX_OBSERVATIONS]:
        if not isinstance(o, dict):
            continue
        title = str(o.get("title", "")).strip()[:200]
        if not title:
            continue
        sev = str(o.get("severity", "low")).strip().lower()
        if sev not in SEVERITIES:
            sev = "low"
        cat = str(o.get("category", "other")).strip().lower()
        if cat not in CATEGORIES:
            cat = "other"
        evidence = []
        for e in (o.get("evidence") or [])[:5]:
            if not isinstance(e, dict):
                continue
            dk = str(e.get("doc_key", "")).strip()
            if dk not in valid_docs:  # never cite a doc that isn't in the case
                continue
            page = e.get("page")
            if not isinstance(page, int) or page < 1:
                page = None
            evidence.append({"doc_key": dk, "page": page,
                             "snippet": str(e.get("snippet", ""))[:300]})
        if not evidence:
            continue  # the prompt's contract: no citation, no observation
        out.append({
            "id": _obs_id(title, cat),
            "title": title,
            "severity": sev,
            "category": cat,
            "reasoning": str(o.get("reasoning", "")).strip()[:1200],
            "evidence": evidence,
            "recommendation": str(o.get("recommendation", "")).strip()[:300],
        })
    order = {"high": 0, "medium": 1, "low": 2}
    out.sort(key=lambda o: (order[o["severity"]], o["title"]))
    return {"narrative": narrative, "observations": out}


async def run_review(case_id: str, force: bool = False, api_key: Optional[str] = None) -> dict:
    """Get (or compute) the whole-case review. Returns
    {generated_at, fingerprint, narrative, observations, error?}. Cached unless
    the documents or the checklist changed, or force=True. Never raises."""
    from hl_verifier.pipeline.evaluate import discover_documents

    id_to_path, _ = discover_documents(case_id)
    if not id_to_path:
        return {"generated_at": _now(), "fingerprint": "", "narrative": "",
                "observations": [], "error": "no documents in this case yet"}
    fp = case_fingerprint(id_to_path)
    if not force:
        cached = read_cached(case_id, fp)
        if cached is not None:
            return cached

    if not extraction.GEMINI_AVAILABLE:
        return {"generated_at": _now(), "fingerprint": fp, "narrative": "",
                "observations": [],
                "error": f"AI review unavailable ({extraction._GEMINI_INIT_ERROR})"}

    context, id_to_path = await _build_context(case_id, api_key)
    valid_docs = set(id_to_path) | {extraction.doc_type_of(d) for d in id_to_path}
    prompt = _PROMPT.format(context=context)

    last_err = "unknown error"
    for attempt in range(config.GEMINI_MAX_RETRIES + 1):
        try:
            raw = await asyncio.wait_for(
                asyncio.to_thread(extraction._gen, [prompt], True, api_key),
                timeout=config.GEMINI_TIMEOUT_S * 2,  # whole-case: bigger budget
            )
            obj = extraction._coerce_json(raw)
            if obj is None:
                last_err = "model did not return parseable JSON"
            else:
                clean = _sanitise(obj, valid_docs)
                review = {"generated_at": _now(), "fingerprint": fp, **clean}
                try:
                    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
                    _cache_path(case_id).write_text(
                        json.dumps(review, ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass
                return review
        except asyncio.TimeoutError:
            last_err = f"timeout after {config.GEMINI_TIMEOUT_S * 2}s"
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
        if attempt < config.GEMINI_MAX_RETRIES:
            await asyncio.sleep(1.5 * (attempt + 1))

    return {"generated_at": _now(), "fingerprint": fp, "narrative": "",
            "observations": [], "error": f"AI review failed ({last_err})"}
