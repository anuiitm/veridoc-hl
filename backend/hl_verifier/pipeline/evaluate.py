"""
Case evaluator -- composes checklist + extractions + reconciliation + recorded
decisions into the structure the UI/API consumes.

Status derivation is centralised here so it can be reviewed in one place.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

import asyncio

from hl_verifier import config
from hl_verifier.storage import store
from hl_verifier.storage import checklist_store
from hl_verifier.checklist import ChecklistItem, EvalMode
from hl_verifier.extraction import (DocumentExtraction, ExtractedField,
                                    doc_type_of, extract_documents,
                                    merge_extractions)
from hl_verifier.models import VerificationStatus, allowed_actions_for
from hl_verifier.pipeline import ai_check
from hl_verifier.rules.policy import POLICY_RULES
from hl_verifier.rules.reconciliation import (RECON_RULES, ReconResult,
                                              fmt_inr, parse_amount)


# --- Document discovery ------------------------------------------------------
def _canonical_key(stem: str) -> Optional[str]:
    norm = re.sub(r"[^a-z0-9]", "", stem.lower())
    if norm in config.FILENAME_ALIASES:
        return config.FILENAME_ALIASES[norm]
    if norm in config.DOC_KEYS:
        return norm
    return None


def discover_documents(case_id: str) -> tuple[dict[str, Path], list[str]]:
    """Return (doc_id -> path, list of unrecognised filenames).

    A case may hold several documents of the same type (e.g. a main and a
    supplementary loan agreement). Each physical PDF gets a stable doc_id: the
    first document of a type is the bare type ("loan_agreement"), the rest are
    suffixed ("loan_agreement__2", ...). The type is recovered from the id via
    doc_type_of. A single-document type therefore yields {type: path} exactly as
    before, so all single-doc behaviour is unchanged."""
    case_dir = config.DATA_DIR / case_id
    by_type: dict[str, list[Path]] = {}
    unknown: list[str] = []
    if not case_dir.is_dir():
        return {}, unknown
    for p in sorted(case_dir.iterdir()):
        if not p.is_file() or p.suffix.lower() != ".pdf":
            continue
        base = p.stem.split("__", 1)[0]   # drop our "__N" instance suffix, if any
        key = _canonical_key(base)
        if key is None:
            unknown.append(p.name)
        else:
            by_type.setdefault(key, []).append(p)
    id_to_path: dict[str, Path] = {}
    for key, paths in by_type.items():
        for i, path in enumerate(sorted(paths)):
            doc_id = key if i == 0 else f"{key}__{i + 1}"
            id_to_path[doc_id] = path
    return id_to_path, unknown


def group_ids_by_type(id_to_path: dict[str, Path]) -> dict[str, list[str]]:
    """Group physical doc_ids by their canonical type, preserving order."""
    out: dict[str, list[str]] = {}
    for doc_id in id_to_path:
        out.setdefault(doc_type_of(doc_id), []).append(doc_id)
    return out


def list_cases() -> list[str]:
    if not config.DATA_DIR.is_dir():
        return []
    return sorted(p.name for p in config.DATA_DIR.iterdir() if p.is_dir())


# --- AUTO_DOC rules ----------------------------------------------------------
# Each returns (status, finding, confidence) given the document extraction.
def _truthy(ef: ExtractedField) -> bool:
    v = ef.value
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("true", "yes", "y", "present", "1")


def _rule_present(de: DocumentExtraction):
    return (VerificationStatus.VERIFIED, "Document present.", "high")


def _rule_fi_residence(de):
    ef = de.get("residence_verdict")
    if ef.value is None:
        return (VerificationStatus.MANUAL_REVIEW, "Residence verdict not found; verify.", "low")
    if "negative" in str(ef.value).lower():
        return (VerificationStatus.EXCEPTION, f"Residence FI: {ef.value}.", "high")
    return (VerificationStatus.VERIFIED, f"Residence FI: {ef.value}.", ef.confidence)


def _rule_fi_office(de):
    ef = de.get("office_verdict")
    if ef.value is None:
        return (VerificationStatus.MANUAL_REVIEW, "Office verdict not found; verify.", "low")
    if "negative" in str(ef.value).lower():
        return (VerificationStatus.EXCEPTION, f"Office FI: {ef.value}.", "high")
    return (VerificationStatus.VERIFIED, f"Office FI: {ef.value}.", ef.confidence)


# Tokens that mark a KYC line as failed. Multi-word negatives ("not matched")
# are checked as phrases so a bare "matched" is not misread as a failure.
_KYC_BAD = ("not match", "mismatch", "not verif", "not seed", "not found",
            "negative", "fail", "invalid", "inoperative", "discrep", "absent",
            "missing", "rejected", "refer")


def _rule_kyc_verification(de):
    """Surface the actual KYC verification recorded in the RCU report (Aadhaar /
    PAN / bank statement) rather than merely asserting the report exists. KYC is
    treated as 'present' if ANY identity detail is shown (a status, a result, a
    masked number, or a list of documents checked) — the report rarely uses one
    fixed wording. An explicit negative is an exception; otherwise verified;
    nothing found at all routes to a human (and usually means the cached
    extraction predates these fields — re-run warm.py)."""
    fields = [("aadhaar_result", "Aadhaar"), ("pan_result", "PAN"),
              ("bank_statement_result", "Bank statement")]
    parts, found, bad = [], False, False
    for fname, label in fields:
        ef = de.get(fname)
        v = ef.value
        if v is None or str(v).strip() == "":
            continue
        found = True
        s = str(v).strip()
        parts.append(f"{label}: {s}")
        if any(w in s.lower() for w in _KYC_BAD):
            bad = True
    docs_ef = de.get("kyc_documents")
    if docs_ef.value not in (None, "") and str(docs_ef.value).strip():
        found = True
        parts.append(f"Documents: {docs_ef.value}")
    if not found:
        return (VerificationStatus.MANUAL_REVIEW,
                "KYC details (Aadhaar/PAN/bank) not parsed from RCU; if the report "
                "shows them, re-run extraction (warm.py) — the cache may predate "
                "these fields.", "low")
    detail = "; ".join(parts)
    if bad:
        return (VerificationStatus.EXCEPTION,
                f"KYC verification flagged — {detail}.", "medium")
    return (VerificationStatus.VERIFIED, f"KYC verified in RCU — {detail}.", "medium")


def _rule_rcu_clear(de):
    ef = de.get("verdict")
    if ef.value is None:
        return (VerificationStatus.MANUAL_REVIEW, "RCU verdict not found; verify.", "low")
    v = str(ef.value).lower()
    if "negative" in v or "refer" in v:
        return (VerificationStatus.EXCEPTION, f"RCU verdict: {ef.value}.", "high")
    return (VerificationStatus.VERIFIED, f"RCU verdict: {ef.value}.", ef.confidence)


def _rule_legal_title(de):
    ef = de.get("title_status")
    if ef.value is None:
        return (VerificationStatus.MANUAL_REVIEW, "Title status not found; verify.", "low")
    v = str(ef.value).lower()
    if any(w in v for w in ("clear", "marketable", "mortgageable")):
        return (VerificationStatus.VERIFIED, f"Title: {ef.value}.", ef.confidence)
    return (VerificationStatus.EXCEPTION, f"Title status flagged: {ef.value}.", "medium")


def _rule_legal_no_encumbrance(de):
    ef = de.get("encumbrances")
    if ef.value is None:
        return (VerificationStatus.MANUAL_REVIEW, "Encumbrance position not found; verify.", "low")
    v = str(ef.value).strip().lower()
    clean = {"none", "nil", "no encumbrance", "no encumbrances",
             "no charges", "no charge", "clear", "no liabilities"}
    # Words that signal a carve-out or a subsisting charge even inside an
    # otherwise-negative sentence; force a human look rather than auto-clearing.
    red_flags = ("except", "mortgage", "charge", "lien", "lis pendens",
                 "attachment", "subsisting", "pending")
    if v in clean and not any(w in v for w in red_flags):
        return (VerificationStatus.VERIFIED, "No encumbrance reported.", ef.confidence)
    if (v.startswith(("none", "nil", "no encumbrance")) and len(v) <= 40
            and not any(w in v for w in red_flags)):
        return (VerificationStatus.VERIFIED, "No encumbrance reported.", ef.confidence)
    return (VerificationStatus.EXCEPTION, f"Encumbrance position to review: {ef.value}.", "medium")


def _rule_value_present(de):
    ef = de.get("market_value")
    if parse_amount(ef.value) is None:
        return (VerificationStatus.MANUAL_REVIEW, "Valuation not parseable; verify.", "low")
    return (VerificationStatus.VERIFIED, f"Valuation stated: {ef.value}.", ef.confidence)


def _rule_enduse_present(de):
    ef = de.get("declared_end_use")
    if ef.value is None:
        return (VerificationStatus.MANUAL_REVIEW, "End-use not stated; verify.", "low")
    return (VerificationStatus.VERIFIED, f"End-use declared: {ef.value}.", ef.confidence)


def _rule_drl_present_signed(de):
    sig = de.get("borrower_signature_present")
    amt = de.get("requested_amount")
    blanks = de.get("blanks_unfilled")
    if not _truthy(sig):
        return (VerificationStatus.EXCEPTION, "DRL present but signature not detected.", "low")
    if _truthy(blanks) or (isinstance(blanks.value, str)
                           and blanks.value.strip().lower().startswith("yes")):
        return (VerificationStatus.EXCEPTION,
                f"DRL signed but the form has unfilled blanks: {blanks.value}.", "medium")
    return (VerificationStatus.VERIFIED, f"DRL signed; amount {amt.value}.", amt.confidence)


def _rule_affidavit_complete(de):
    """Is the affidavit FORM itself properly filled in — no empty blanks where
    the deponent's details / property / date / place should be — and executed?
    Sign/seal/notary authenticity stays with the I3 sign-off line; this line is
    about completeness of the content."""
    blanks = de.get("blanks_unfilled")
    exec_date = de.get("execution_date")
    name = de.get("deponent_name")
    if _truthy(blanks) or (isinstance(blanks.value, str)
                           and blanks.value.strip().lower().startswith("yes")):
        return (VerificationStatus.EXCEPTION,
                f"Affidavit has unfilled blanks: {blanks.value}.", "medium")
    if blanks.value is None and exec_date.value is None and name.value is None:
        return (VerificationStatus.MANUAL_REVIEW,
                "Could not assess whether the affidavit is fully filled in; "
                "verify manually (re-run warm.py if the cache predates this check).",
                "low")
    bits = []
    if name.value:
        bits.append(f"deponent {name.value}")
    if exec_date.value:
        bits.append(f"executed {exec_date.value}")
    detail = "; ".join(bits) or "no blank fields detected"
    return (VerificationStatus.VERIFIED,
            f"Affidavit appears fully filled ({detail}).", blanks.confidence)


def _rule_sanction_present(de):
    amt = de.get("sanctioned_amount")
    if amt.value is None:
        return (VerificationStatus.MANUAL_REVIEW, "Sanction terms not parsed; verify.", "low")
    return (VerificationStatus.VERIFIED, f"Sanction present; amount {amt.value}.", amt.confidence)


def _rule_insurance_present(de):
    sa = de.get("sum_assured")
    if sa.value is None:
        return (VerificationStatus.MANUAL_REVIEW, "Insurance details not parsed; verify.", "low")
    return (VerificationStatus.VERIFIED, f"Insurance present; sum assured {sa.value}.", sa.confidence)


def _rule_insurance_bank_interest(de):
    ef = de.get("bank_interest_noted")
    if _truthy(ef):
        return (VerificationStatus.VERIFIED, "Lender interest noted on policy.", ef.confidence)
    return (VerificationStatus.EXCEPTION, "Lender interest not detected on policy.", "low")


AUTO_DOC_RULES = {
    "present": _rule_present,
    "fi_residence_positive": _rule_fi_residence,
    "fi_office_positive": _rule_fi_office,
    "rcu_clear": _rule_rcu_clear,
    "kyc_verification": _rule_kyc_verification,
    "legal_title_clear": _rule_legal_title,
    "legal_no_encumbrance": _rule_legal_no_encumbrance,
    "technical_value_present": _rule_value_present,
    "enduse_present": _rule_enduse_present,
    "drl_present_signed": _rule_drl_present_signed,
    "affidavit_complete": _rule_affidavit_complete,
    "sanction_present": _rule_sanction_present,
    "insurance_present": _rule_insurance_present,
    "insurance_bank_interest": _rule_insurance_bank_interest,
}

# The decision logic of each auto rule, stated in plain words. Shown under the
# verdict as "How this was decided" so the proof is the rule itself, not the
# checker's trust in it. Keep in sync with the rule functions above.
_RULE_BASIS = {
    "present": ("Passes when the document is present in the file set; its "
                "content is judged by the other lines, not this one."),
    "fi_residence_positive": ("The FI agency's residence verdict is read "
                              "verbatim; a verdict containing 'negative' is an "
                              "exception; no verdict found → human review."),
    "fi_office_positive": ("The FI agency's office verdict is read verbatim; a "
                           "verdict containing 'negative' is an exception; no "
                           "verdict found → human review."),
    "rcu_clear": ("The RCU verdict is read verbatim; 'negative' or 'refer' is "
                  "an exception; anything else passes; no verdict found → "
                  "human review."),
    "kyc_verification": ("Aadhaar / PAN / bank-statement results are read from "
                         "the RCU report; ANY result containing a failure word "
                         "(not matched, mismatch, not verified, not found, "
                         "negative, fail, invalid, inoperative, discrepancy, "
                         "missing, rejected, refer) is an exception; nothing "
                         "readable → human review."),
    "legal_title_clear": ("Passes only if the advocate's opinion contains "
                          "'clear', 'marketable' or 'mortgageable'; any other "
                          "wording is flagged for review."),
    "legal_no_encumbrance": ("Passes only if the stated position reads none / "
                             "nil / no encumbrance AND contains no carve-out "
                             "word (except, mortgage, charge, lien, lis "
                             "pendens, attachment, subsisting, pending); "
                             "otherwise flagged for review."),
    "technical_value_present": ("The stated market value must parse as an "
                                "amount (figures or words); unparseable → "
                                "human review."),
    "enduse_present": "The declared end-use must be stated; missing → human review.",
    "drl_present_signed": ("Exception if the borrower's signature is not "
                           "detected OR the form has unfilled blanks; "
                           "otherwise passes, quoting the requested amount."),
    "affidavit_complete": ("Exception if the affidavit has unfilled blanks "
                           "(empty lines/underscores where details belong); "
                           "passes when no blanks are detected and deponent / "
                           "execution details are readable; nothing assessable "
                           "→ human review."),
    "sanction_present": ("Passes when the sanctioned amount is readable from "
                         "the letter; otherwise → human review."),
    "insurance_present": ("Passes when the sum assured is readable from the "
                          "policy; otherwise → human review."),
    "insurance_bank_interest": ("Passes only if the lender's interest / "
                                "hypothecation endorsement is detected on the "
                                "policy; not detected → exception."),
}


# --- Case attributes (for CONDITIONAL items) --------------------------------
def derive_attributes(ext: dict[str, DocumentExtraction]) -> dict[str, bool]:
    attrs = {"ticket_ge_5cr": False}
    de = ext.get("sanction")
    if de is not None and de.ok:
        amt = parse_amount(de.get("sanctioned_amount").value)
        if amt is not None and amt >= config.TITLE_VETTING_THRESHOLD:
            attrs["ticket_ge_5cr"] = True
    return attrs


def _condition_calc(item: ChecklistItem, ext: dict[str, DocumentExtraction],
                    applies: bool) -> dict:
    """The applicability arithmetic for a CONDITIONAL item, shown to the
    checker: 'not applicable' must be a proven verdict, not a silent skip."""
    if item.condition != "ticket_ge_5cr":
        return {"title": "Applicability check",
                "formula": (f"Rule: this checkpoint applies only when the case "
                            f"attribute '{item.condition}' holds."),
                "result": "Applies to this case." if applies else "Does not apply."}
    thr = config.TITLE_VETTING_THRESHOLD
    de = ext.get("sanction")
    ef = (de.get("sanctioned_amount")
          if de is not None and de.ok else ExtractedField())
    amt = parse_amount(ef.value)
    steps = []
    if ef.value is not None:
        steps.append({"label": "Sanctioned amount",
                      "value": fmt_inr(amt) if amt is not None else "unparseable",
                      "raw": str(ef.value),
                      "doc": ef.source or "sanction", "page": ef.page})
    if amt is None:
        result = (f"Sanctioned amount not readable — treated as below "
                  f"{fmt_inr(thr)}. If this is actually a ≥ {fmt_inr(thr)} "
                  f"ticket, perform this check manually.")
    else:
        result = (f"{fmt_inr(amt)} {'≥' if applies else '<'} {fmt_inr(thr)} → "
                  f"{'applies' if applies else 'not applicable'}.")
    return {"title": "Applicability check", "steps": steps,
            "formula": (f"Rule: this checkpoint applies only when the "
                        f"sanctioned amount is {fmt_inr(thr)} or more."),
            "result": result}


# --- Status derivation per item ---------------------------------------------
SIGNOFF_FIELDS = {
    "legal": [("advocate_signature_present", "advocate signature"),
              ("advocate_seal_present", "advocate seal")],
    "technical": [("valuer_signature_present", "valuer signature"),
                  ("valuer_seal_present", "valuer seal")],
    "loan_agreement": [("borrower_signature_present", "borrower signature")],
    "affidavit": [("signature_present", "deponent signature"),
                  ("notarised", "notarisation"), ("stamp_present", "stamp")],
}

_SIG_KINDS = ("signature", "initials", "seal", "thumb")


def _truthy_val(v) -> bool:
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("true", "yes", "y", "present", "1")


def sanitise_signature_points(de: DocumentExtraction) -> list[dict]:
    """Normalise the extracted per-page signature inventory. A document (a
    loan agreement especially) can require marks on MANY pages — one summary
    boolean hides a missing page-7 initial, so each expected mark is tracked
    as its own row: page, who signs, what kind of mark, and whether it is
    visibly made."""
    ef = de.get("signature_points")
    raw = ef.value
    pts: list[dict] = []
    if not isinstance(raw, list):
        return pts
    for p in raw[:60]:
        if not isinstance(p, dict):
            continue
        page = p.get("page")
        if isinstance(page, float) and page.is_integer():
            page = int(page)
        if not isinstance(page, int) or page < 1:
            page = None
        kind = str(p.get("kind", "signature")).strip().lower()
        if kind not in _SIG_KINDS:
            kind = "signature"
        pts.append({
            "page": page,
            "party": (str(p.get("party", "") or "unknown").strip() or "unknown")[:60],
            "kind": kind,
            "present": _truthy_val(p.get("present")),
            "snippet": str(p.get("snippet", ""))[:200],
            "doc_id": ef.source or de.doc_key,
        })
    pts.sort(key=lambda x: (x["page"] or 10**6, x["party"]))
    return pts


def _evidence_from_field(doc_key: str, ef: ExtractedField) -> list[dict]:
    src = ef.source or doc_key   # point at the physical PDF the value came from
    if ef.page is None and not ef.snippet:
        return [{"doc_key": src, "page": None, "snippet": ""}]
    return [{"doc_key": src, "page": ef.page, "snippet": ef.snippet}]


def _evidence_from_recon(values: dict[str, dict]) -> list[dict]:
    out = []
    for doc_key, cell in values.items():
        # property identity nests survey/address; flatten to first with a page
        if "page" in cell:
            out.append({"doc_key": cell.get("doc_id") or doc_key,
                        "page": cell.get("page"),
                        "snippet": cell.get("snippet", ""),
                        "value": cell.get("display", "")})
        else:
            for sub in cell.values():
                out.append({"doc_key": sub.get("doc_id") or doc_key,
                            "page": sub.get("page"),
                            "snippet": sub.get("snippet", ""),
                            "value": sub.get("display", "")})
                break
    return out


def _evaluate_item(item: ChecklistItem, ext: dict[str, DocumentExtraction],
                   attrs: dict[str, bool]) -> dict:
    status = VerificationStatus.MANUAL_REVIEW
    finding = ""
    confidence = "medium"
    evidence: list[dict] = []
    extra: dict = {}

    mode = item.mode
    # Resolve CONDITIONAL into either NOT_APPLICABLE or its inner mode. Either
    # way the trigger arithmetic is attached, so the checker can see WHY it
    # (does not) apply and against which threshold.
    cond_calc = None
    if mode == EvalMode.CONDITIONAL:
        applies = attrs.get(item.condition, False)
        cond_calc = _condition_calc(item, ext, applies)
        if not applies:
            return _pack(item, VerificationStatus.NOT_APPLICABLE,
                         "Conditional item does not apply to this case.",
                         "high", [], {"calculation": cond_calc})
        mode = item.inner_mode or EvalMode.MANUAL

    if mode == EvalMode.SYSTEM:
        status = VerificationStatus.PENDING_SYSTEM_DATA
        finding = "Requires LOS / system data (not yet available)."
        confidence = "high"

    elif mode == EvalMode.MANUAL:
        status = VerificationStatus.MANUAL_REVIEW
        finding = "Requires manual review."
        confidence = "high"

    elif mode == EvalMode.SIGNOFF:
        de = ext.get(item.source_doc)
        if de is None:
            status = VerificationStatus.DOCUMENT_MISSING
            finding = f"{item.source_doc} not in file set."
            confidence = "high"
        elif not de.ok:
            # The document is present but could not be read automatically. It
            # is not missing; a human must inspect it for the marks anyway.
            status = VerificationStatus.NEEDS_SIGNOFF
            finding = (f"Could not auto-detect signatures/seal "
                       f"({de.error}); confirm in document.")
            confidence = "low"
        else:
            # Preferred: the per-page signature inventory. Every expected mark
            # (each page's signature/initials/seal) is reported individually so
            # a mark missing on ONE page is visible, not averaged away.
            pts = sanitise_signature_points(de)
            if pts:
                missing = [p for p in pts if not p["present"]]
                made = len(pts) - len(missing)
                if missing:
                    miss_desc = "; ".join(
                        f"{p['party']} {p['kind']}"
                        + (f" on p.{p['page']}" if p["page"] else "")
                        for p in missing[:6])
                    finding = (f"{made} of {len(pts)} expected marks made; "
                               f"MISSING: {miss_desc}"
                               + (" (and more)" if len(missing) > 6 else "")
                               + " — confirm each mark's authenticity.")
                else:
                    finding = (f"All {len(pts)} expected marks detected across "
                               f"the document — confirm authenticity.")
                status = VerificationStatus.NEEDS_SIGNOFF
                confidence = "low" if missing else "medium"
                evidence = [{"doc_key": p["doc_id"], "page": p["page"],
                             "snippet": p["snippet"]}
                            for p in pts if p["page"] or p["snippet"]][:12]
                extra["signature_points"] = pts
            else:
                # Fallback: the summary booleans (older cache or list not found).
                parts = []
                for fname, label in SIGNOFF_FIELDS.get(item.source_doc, []):
                    ef = de.get(fname)
                    detected = _truthy(ef)
                    parts.append(f"{label}: {'detected' if detected else 'not detected'}")
                    if ef.page is not None or ef.snippet:
                        evidence.append({"doc_key": ef.source or item.source_doc,
                                         "page": ef.page, "snippet": ef.snippet})
                status = VerificationStatus.NEEDS_SIGNOFF
                finding = "; ".join(parts) + " -- confirm authenticity."
                confidence = "medium"

    elif mode == EvalMode.AUTO_DOC:
        de = ext.get(item.source_doc)
        if de is None:
            status = VerificationStatus.DOCUMENT_MISSING
            finding = f"{item.source_doc} not in file set."
            confidence = "high"
        elif not de.ok:
            status = VerificationStatus.MANUAL_REVIEW
            finding = f"Could not read {item.source_doc} automatically ({de.error})."
            confidence = "low"
        else:
            rule = AUTO_DOC_RULES.get(item.rule)
            if rule is None:
                status = VerificationStatus.MANUAL_REVIEW
                finding = f"No rule implemented for '{item.rule}'; verify manually."
                confidence = "low"
            else:
                # Fault isolation: a rule tripping on a malformed extracted
                # value must degrade THIS line to manual review, never 500 the
                # whole case. The model can return any shape; rules are code.
                try:
                    status, finding, confidence = rule(de)
                except Exception as exc:
                    status = VerificationStatus.MANUAL_REVIEW
                    finding = (f"Automatic check errored "
                               f"({type(exc).__name__}); verify manually.")
                    confidence = "low"
                # Attach evidence from the primary field the rule cares about.
                primary = _PRIMARY_FIELD.get(item.rule)
                if primary:
                    evidence = _evidence_from_field(item.source_doc, de.get(primary))
                # Show the checker HOW this was decided: the plain-words rule
                # plus the verbatim value it was applied to. The verdict must
                # be re-derivable by a human, not taken on faith.
                basis = _RULE_BASIS.get(item.rule)
                if basis:
                    basis_steps = []
                    if primary:
                        ef = de.get(primary)
                        if ef.value is not None:
                            basis_steps.append(
                                {"label": primary.replace("_", " "),
                                 "value": str(ef.value)[:160],
                                 "doc": ef.source or item.source_doc,
                                 "page": ef.page})
                    extra["calculation"] = {"title": "How this was decided",
                                            "steps": basis_steps,
                                            "formula": basis}

    elif mode in (EvalMode.AUTO_RECON, EvalMode.AUTO_POLICY):
        rules = POLICY_RULES if mode == EvalMode.AUTO_POLICY else RECON_RULES
        fn = rules.get(item.rule)
        if fn is None:
            status = VerificationStatus.MANUAL_REVIEW
            finding = f"No rule implemented for '{item.rule}'."
            confidence = "low"
        else:
            try:
                res: ReconResult = fn(item, ext)
                status, finding, confidence = res.status, res.finding, res.confidence
                evidence = _evidence_from_recon(res.values)
                extra = dict(res.extra)
                extra["recon_values"] = res.values
            except Exception as exc:  # same fault isolation as AUTO_DOC
                status = VerificationStatus.MANUAL_REVIEW
                finding = (f"Automatic check errored "
                           f"({type(exc).__name__}); verify manually.")
                confidence = "low"

    # A conditional item that DOES apply keeps its trigger arithmetic visible
    # (unless the inner rule produced its own calculation).
    if cond_calc is not None and "calculation" not in extra:
        extra["calculation"] = cond_calc

    return _pack(item, status, finding, confidence, evidence, extra)


_PRIMARY_FIELD = {
    "fi_residence_positive": "residence_verdict",
    "fi_office_positive": "office_verdict",
    "rcu_clear": "verdict",
    "kyc_verification": "aadhaar_result",
    "legal_title_clear": "title_status",
    "legal_no_encumbrance": "encumbrances",
    "technical_value_present": "market_value",
    "enduse_present": "declared_end_use",
    "drl_present_signed": "requested_amount",
    "affidavit_complete": "blanks_unfilled",
    "sanction_present": "sanctioned_amount",
    "insurance_present": "sum_assured",
    "insurance_bank_interest": "bank_interest_noted",
}

# Triage ranking: lower sorts first. Exceptions, then things needing a human,
# then missing/pending, then clean, then N/A.
_RANK = {
    VerificationStatus.EXCEPTION: 0,
    VerificationStatus.NEEDS_SIGNOFF: 1,
    VerificationStatus.MANUAL_REVIEW: 1,
    VerificationStatus.DOCUMENT_MISSING: 2,
    VerificationStatus.PENDING_SYSTEM_DATA: 3,
    VerificationStatus.VERIFIED: 4,
    VerificationStatus.NOT_APPLICABLE: 5,
}


def _pack(item: ChecklistItem, status, finding, confidence, evidence, extra) -> dict:
    # Low-confidence auto results are flagged for attention even if "verified".
    needs_attention = (status in (VerificationStatus.EXCEPTION,
                                  VerificationStatus.NEEDS_SIGNOFF,
                                  VerificationStatus.MANUAL_REVIEW)
                       or (status == VerificationStatus.VERIFIED
                           and confidence == "low"))
    return {
        "id": item.id,
        "section": item.section,
        "text": item.text,
        "mode": item.mode.value,
        "source_doc": item.source_doc,
        "status": status.value,
        "finding": finding,
        "confidence": confidence,
        "needs_attention": needs_attention,
        "evidence": evidence,
        "extra": extra,
        "allowed_actions": allowed_actions_for(status),
        "rank": _RANK.get(status, 9),
        "decision": None,  # filled in by evaluate_case
    }


# --- Case-at-a-glance summary -------------------------------------------------
# The header the checker reads FIRST: who, what product, how much, which
# property. Purely deterministic (built from the extracted fields, each value
# traceable to its page); the AI narrative is added separately by case_review.
def _summary_field(ext: dict[str, DocumentExtraction], label: str,
                   candidates: list[tuple[str, str]]) -> dict:
    """First non-null value among (doc_type, field_name) candidates."""
    for doc_type, fname in candidates:
        de = ext.get(doc_type)
        if de is None or not de.ok:
            continue
        ef = de.get(fname)
        if ef.value not in (None, ""):
            return {"label": label, "value": str(ef.value),
                    "doc_key": ef.source or doc_type, "page": ef.page}
    return {"label": label, "value": None, "doc_key": None, "page": None}


def build_case_summary(ext: dict[str, DocumentExtraction],
                       type_to_ids: dict[str, list[str]]) -> dict:
    fields = [
        _summary_field(ext, "Applicant",
                       [("sanction", "applicant_name"),
                        ("loan_agreement", "borrower_name"),
                        ("technical", "applicant_name"),
                        ("legal", "applicant_name")]),
        _summary_field(ext, "Co-applicant(s)",
                       [("sanction", "co_applicant_names")]),
        _summary_field(ext, "Product",
                       [("sanction", "product_type")]),
        _summary_field(ext, "Sanctioned amount",
                       [("sanction", "sanctioned_amount")]),
        _summary_field(ext, "Interest rate",
                       [("sanction", "roi")]),
        _summary_field(ext, "Tenure (months)",
                       [("sanction", "tenure_months")]),
        _summary_field(ext, "Sanction date",
                       [("sanction", "sanction_date")]),
        _summary_field(ext, "Requested for disbursement",
                       [("drl", "requested_amount")]),
        _summary_field(ext, "Property",
                       [("technical", "property_address"),
                        ("legal", "property_address"),
                        ("sanction", "property_address")]),
        _summary_field(ext, "Survey / plot no.",
                       [("technical", "survey_or_plot_no"),
                        ("legal", "survey_or_plot_no")]),
        _summary_field(ext, "Valuation",
                       [("technical", "market_value")]),
        _summary_field(ext, "Insurance cover",
                       [("insurance", "sum_assured")]),
        _summary_field(ext, "Insurance valid till",
                       [("insurance", "policy_end")]),
        _summary_field(ext, "Declared end-use",
                       [("enduse", "declared_end_use")]),
    ]
    # Computed LTV, with both inputs traceable via their own rows above.
    loan = None
    val = None
    de = ext.get("sanction")
    if de is not None and de.ok:
        loan = parse_amount(de.get("sanctioned_amount").value)
    de = ext.get("technical")
    if de is not None and de.ok:
        val = parse_amount(de.get("market_value").value)
    ltv = {"label": "LTV (loan / valuation)", "value": None,
           "doc_key": None, "page": None}
    if loan and val:
        ltv["value"] = f"{loan / val:.1%}"
        # The working, not just the answer — the checker can redo the division.
        ltv["detail"] = f"= {fmt_inr(loan)} ÷ {fmt_inr(val)}"
    fields.append(ltv)
    return {"fields": fields}


# --- Compliance documents (OTC / PDD) ------------------------------------------
# OTC = "Other Terms & Conditions to comply BEFORE disbursement" (must be in
# the file now); PDD = "Post-Disbursement Documents" (allowed to arrive after
# money moves, but must be tracked). Requirements come from TWO places: the
# sanction letter's conditions and the legal report's list of documents to be
# collected/produced. This block merges both into one tracker shown right
# under the case summary, every row linked to the page that demands it.
def build_compliance(ext: dict[str, DocumentExtraction]) -> dict:
    entries: list[dict] = []

    def _add(source: str, text, when, page, snippet, doc_id):
        text = str(text or "").strip()
        if not text:
            return
        when = str(when or "UNKNOWN").upper()
        if when not in ("OTC", "PDD"):
            when = "UNKNOWN"
        if isinstance(page, float) and page.is_integer():
            page = int(page)
        if not isinstance(page, int) or page < 1:
            page = None
        entries.append({"source": source, "doc_id": doc_id, "text": text[:400],
                        "type": when, "page": page,
                        "snippet": str(snippet or "")[:200]})

    de = ext.get("sanction")
    if de is not None and de.ok:
        ef = de.get("conditions")
        if isinstance(ef.value, list):
            for c in ef.value:
                if isinstance(c, str):
                    _add("sanction", c, "UNKNOWN", None, "", ef.source or "sanction")
                elif isinstance(c, dict):
                    _add("sanction", c.get("text"), c.get("type"),
                         c.get("page"), c.get("snippet"), ef.source or "sanction")

    de = ext.get("legal")
    if de is not None and de.ok:
        ef = de.get("documents_to_collect")
        if isinstance(ef.value, list):
            for c in ef.value:
                if isinstance(c, str):
                    _add("legal", c, "UNKNOWN", None, "", ef.source or "legal")
                elif isinstance(c, dict):
                    _add("legal", c.get("text"), c.get("when"),
                         c.get("page"), c.get("snippet"), ef.source or "legal")

    order = {"OTC": 0, "PDD": 1, "UNKNOWN": 2}
    entries.sort(key=lambda e: (order[e["type"]], e["source"]))
    return {
        "entries": entries[:80],
        "otc": sum(1 for e in entries if e["type"] == "OTC"),
        "pdd": sum(1 for e in entries if e["type"] == "PDD"),
        "unclassified": sum(1 for e in entries if e["type"] == "UNKNOWN"),
    }


# --- Evaluation ---------------------------------------------------------------
async def compute_case(case_id: str, use_cache: bool = True, api_key: Optional[str] = None) -> dict:
    """The expensive, decision-independent part of an evaluation: extraction,
    rules, AI checkpoints, and the case summary. Reviewer decisions are merged
    afterwards (attach_decisions), so this result can be cached and shared
    across concurrent users while decisions stay live."""
    id_to_path, unknown = discover_documents(case_id)
    raw = await extract_documents(id_to_path, use_cache=use_cache, api_key=api_key) if id_to_path else {}
    type_to_ids = group_ids_by_type(id_to_path)
    # Collapse all physical documents of a type into one extraction the checklist
    # and reconciliation consume unchanged.
    ext = {t: merge_extractions(t, [raw[i] for i in ids])
           for t, ids in type_to_ids.items()}
    attrs = derive_attributes(ext)

    # The checklist now lives in the database (dynamic); the built-in list only
    # seeds it on first run.
    checklist = checklist_store.load_active_checklist()

    # Deterministic items evaluate synchronously; AI-evaluated custom
    # checkpoints (ai_check) fan out to Gemini concurrently (content-cached).
    # return_exceptions: one failing checkpoint degrades to manual review
    # instead of failing the whole evaluation.
    ai_items = [it for it in checklist if it.mode == EvalMode.AI_CHECK]
    ai_results = await asyncio.gather(
        *[ai_check.evaluate_ai_item(it, id_to_path, ext, api_key=api_key) for it in ai_items],
        return_exceptions=True,
    ) if ai_items else []
    ai_by_id = {}
    for it, res in zip(ai_items, ai_results):
        if isinstance(res, BaseException):
            res = {"status": VerificationStatus.MANUAL_REVIEW,
                   "finding": (f"AI checkpoint errored "
                               f"({type(res).__name__}); verify manually."),
                   "confidence": "low", "evidence": []}
        ai_by_id[it.id] = res

    items = []
    for it in checklist:
        if it.mode == EvalMode.AI_CHECK:
            res = ai_by_id[it.id]
            items.append(_pack(it, res["status"], res["finding"],
                               res["confidence"], res["evidence"],
                               {"ai_evaluated": True}))
        else:
            items.append(_evaluate_item(it, ext, attrs))

    items.sort(key=lambda x: (x["rank"], x["id"]))

    counts: dict[str, int] = {}
    for it in items:
        counts[it["status"]] = counts.get(it["status"], 0) + 1

    return {
        "case_id": case_id,
        "checklist_version": checklist_store.version(),
        "case_summary": build_case_summary(ext, type_to_ids),
        "compliance": build_compliance(ext),
        "documents_present": sorted(type_to_ids.keys()),
        # type -> [doc_id, ...] so the UI can show "loan agreement (2)" etc.
        "documents": {t: type_to_ids[t] for t in sorted(type_to_ids)},
        "documents_unrecognised": unknown,
        "documents_missing": [k for k in config.DOC_KEYS if k not in type_to_ids],
        "extraction_errors": {i: r.error for i, r in raw.items() if not r.ok},
        "items": items,
        "summary": {
            "total": len(items),
            "reviewed": 0,
            "open": len(items),
            "status_counts": counts,
        },
    }


def attach_decisions(payload: dict) -> dict:
    """Merge the LATEST reviewer decision per line into a computed payload and
    refresh the reviewed/open counters. Cheap (one SQLite query), so it runs on
    every request even when the computation itself came from the cache."""
    latest = store.latest_decision_per_item(payload["case_id"])
    reviewed = 0
    for it in payload["items"]:
        d = latest.get(it["id"])
        it["decision"] = d
        if d:
            reviewed += 1
    payload["summary"]["reviewed"] = reviewed
    payload["summary"]["open"] = payload["summary"]["total"] - reviewed
    return payload


async def evaluate_case(case_id: str, use_cache: bool = True) -> dict:
    return attach_decisions(await compute_case(case_id, use_cache=use_cache))
