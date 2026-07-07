"""
Evaluation harness — measures whether the system is actually right.

Three commands (run from the project root):

  python eval_harness.py init case_01 [case_02 ...]
      Create labels/<case_id>.json pre-filled with the CURRENT extraction.
      A human then corrects every value against the real documents — the
      corrected file is the "golden" ground truth. Delete a field's key to
      leave it unscored; set it to null to assert "this is genuinely not in
      the document".

  python eval_harness.py run
      Score the current extraction against every labels/*.json and print
      per-document and overall accuracy, plus every mismatch. Run this after
      ANY prompt/model/OCR change: if the numbers drop, the change regressed.

  python eval_harness.py agreement
      Live telemetry from the decision store (review.db): because every
      decision snapshots the AI's verdict at the time, we can compute how
      often humans AGREED with the AI —
        false pass  = AI said verified, human declined   (the dangerous one)
        false alarm = AI raised exception, human overrode (the annoying one)
      plus confirm/dismiss rates on whole-case AI observations. No labelling
      needed; this improves as checkers use the tool.

Scoring is tolerant on purpose: amounts are compared numerically (so
"Rs. 45,00,000" == "4500000"), booleans by truthiness, text by normalised
fuzzy match — we are measuring extraction quality, not formatting luck.
"""
from __future__ import annotations

import asyncio
import difflib
import json
import re
import sqlite3
import sys

from hl_verifier import config
from hl_verifier.extraction import (DOC_FIELDS, extract_documents,
                                    merge_extractions, doc_type_of)
from hl_verifier.pipeline.evaluate import discover_documents, list_cases
from hl_verifier.rules.reconciliation import parse_amount

LABELS_DIR = config.BASE_DIR / "labels"

# List-valued fields are not scored field-by-field (they need their own
# rubric); everything else is.
UNSCORED = {"conditions", "documents_to_collect", "signature_points"}

_BOOLISH = ("_present", "notarised", "blanks_unfilled", "bank_interest_noted")


def _norm(s) -> str:
    return re.sub(r"\s+", " ", str(s).strip().lower())


def _is_boolish(field: str) -> bool:
    return field.endswith(_BOOLISH[0]) or field in _BOOLISH[1:]


def _truthy(v) -> bool:
    if isinstance(v, bool):
        return v
    return _norm(v) in ("true", "yes", "y", "present", "1")


def values_match(field: str, expected, got) -> bool:
    """Tolerant equality: booleans by truthiness, amounts numerically, text by
    normalised/fuzzy comparison."""
    if _is_boolish(field):
        return _truthy(expected) == _truthy(got)
    ea, ga = parse_amount(expected), parse_amount(got)
    if ea is not None and ga is not None:
        return abs(ea - ga) <= max(1.0, 0.001 * ea)
    en, gn = _norm(expected), _norm(got)
    if en == gn:
        return True
    # token-set match handles reordered names ("KUMAR, RAM" vs "RAM KUMAR")
    et, gt = set(en.split()), set(gn.split())
    if et and (et <= gt or gt <= et):
        return True
    return difflib.SequenceMatcher(None, en, gn).ratio() >= 0.88


async def _extract_case(case_id: str) -> dict:
    id_to_path, _ = discover_documents(case_id)
    raw = await extract_documents(id_to_path, use_cache=True)
    by_type: dict[str, list] = {}
    for doc_id, de in raw.items():
        if de.ok:
            by_type.setdefault(doc_type_of(doc_id), []).append(de)
    return {t: merge_extractions(t, parts) for t, parts in by_type.items()}


# --- init -----------------------------------------------------------------------
def cmd_init(case_ids: list[str]) -> None:
    known = set(list_cases())
    LABELS_DIR.mkdir(parents=True, exist_ok=True)
    for cid in case_ids:
        if cid not in known:
            print(f"skip {cid}: not a case under {config.DATA_DIR}")
            continue
        ext = asyncio.run(_extract_case(cid))
        fields: dict[str, dict] = {}
        for doc_type in sorted(ext):
            de = ext[doc_type]
            spec = DOC_FIELDS.get(doc_type, {})
            fields[doc_type] = {
                name: (de.get(name).value if de.get(name).value is not None else None)
                for name in spec if name not in UNSCORED
            }
        out = {
            "_help": ("CORRECT every value against the real document, then "
                      "save. null = 'genuinely not present in the document'. "
                      "DELETE a key to leave it unscored. This file is the "
                      "ground truth the harness scores against."),
            "case_id": cid,
            "fields": fields,
        }
        p = LABELS_DIR / f"{cid}.json"
        p.write_text(json.dumps(out, indent=2, ensure_ascii=False),
                     encoding="utf-8")
        print(f"wrote {p} — now correct it by hand against the documents")


# --- run ------------------------------------------------------------------------
def cmd_run() -> None:
    files = sorted(LABELS_DIR.glob("*.json"))
    if not files:
        print(f"No labels found in {LABELS_DIR}. Run "
              f"'python eval_harness.py init <case_id>' first, then correct "
              f"the file by hand.")
        return
    totals = {"correct": 0, "correct_null": 0, "wrong_value": 0,
              "missed": 0, "spurious": 0}
    mismatches: list[str] = []
    per_doc: dict[str, dict] = {}

    for f in files:
        labels = json.loads(f.read_text(encoding="utf-8"))
        cid = labels["case_id"]
        ext = asyncio.run(_extract_case(cid))
        for doc_type, expected_fields in (labels.get("fields") or {}).items():
            de = ext.get(doc_type)
            slot = per_doc.setdefault(doc_type, dict.fromkeys(totals, 0))
            for field, expected in expected_fields.items():
                if field in UNSCORED:
                    continue
                got = de.get(field).value if de is not None else None
                if expected is None and got is None:
                    cat = "correct_null"
                elif expected is None:
                    cat = "spurious"
                elif got is None:
                    cat = "missed"
                elif values_match(field, expected, got):
                    cat = "correct"
                else:
                    cat = "wrong_value"
                totals[cat] += 1
                slot[cat] += 1
                if cat in ("wrong_value", "missed", "spurious"):
                    mismatches.append(
                        f"  [{cid}/{doc_type}.{field}] {cat}: "
                        f"expected={expected!r} got={got!r}")

    scored = sum(totals.values())
    n_expected = totals["correct"] + totals["wrong_value"] + totals["missed"]
    n_extracted = totals["correct"] + totals["wrong_value"] + totals["spurious"]
    print(f"\n=== Extraction accuracy over {len(files)} labelled case(s), "
          f"{scored} scored fields ===")
    print(f"correct: {totals['correct']}  correct-null: {totals['correct_null']}  "
          f"wrong-value: {totals['wrong_value']}  missed: {totals['missed']}  "
          f"spurious: {totals['spurious']}")
    if scored:
        acc = (totals["correct"] + totals["correct_null"]) / scored
        print(f"accuracy : {acc:.1%}")
    if n_expected:
        print(f"recall   : {totals['correct'] / n_expected:.1%}  "
              f"(of fields truly in the documents, how many we got right)")
    if n_extracted:
        print(f"precision: {totals['correct'] / n_extracted:.1%}  "
              f"(of fields we extracted, how many are right — the trust number)")
    print("\nPer document type:")
    for doc_type in sorted(per_doc):
        s = per_doc[doc_type]
        n = sum(s.values())
        ok = s["correct"] + s["correct_null"]
        print(f"  {doc_type:15s} {ok}/{n} "
              + (f"({ok / n:.0%})" if n else ""))
    if mismatches:
        print("\nMismatches to review (fix the label if the label is wrong!):")
        print("\n".join(mismatches))
    report = {"totals": totals, "per_doc": per_doc, "mismatches": mismatches}
    (config.BASE_DIR / "eval_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nreport written to {config.BASE_DIR / 'eval_report.json'}")


# --- agreement --------------------------------------------------------------------
def cmd_agreement() -> None:
    if not config.DB_PATH.exists():
        print(f"No decision database at {config.DB_PATH} yet.")
        return
    conn = sqlite3.connect(str(config.DB_PATH))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT item_id, action, ai_status_at_decision FROM decisions").fetchall()
    conn.close()
    if not rows:
        print("No decisions recorded yet — agreement telemetry appears as "
              "checkers use the tool.")
        return

    true_pass = false_pass = true_alarm = false_alarm = 0
    obs_confirmed = obs_dismissed = 0
    noisy: dict[str, list[int]] = {}   # item -> [false_alarms, exceptions_seen]
    for r in rows:
        st, act = r["ai_status_at_decision"] or "", r["action"]
        if st == "verified":
            if act == "accept":
                true_pass += 1
            elif act == "decline":
                false_pass += 1
        elif st == "exception":
            slot = noisy.setdefault(r["item_id"], [0, 0])
            slot[1] += 1
            if act == "confirm_issue":
                true_alarm += 1
            elif act == "override_accept":
                false_alarm += 1
                slot[0] += 1
        elif st.startswith("observation:"):
            if act == "confirm_issue":
                obs_confirmed += 1
            elif act == "override_accept":
                obs_dismissed += 1

    print(f"\n=== Human/AI agreement over {len(rows)} decision(s) ===")
    v = true_pass + false_pass
    if v:
        print(f"AI 'verified' lines : {true_pass} accepted, {false_pass} declined "
              f"-> FALSE-PASS rate {false_pass / v:.1%}  "
              f"(the safety number — drive this toward 0)")
    e = true_alarm + false_alarm
    if e:
        print(f"AI 'exception' lines: {true_alarm} confirmed, {false_alarm} overridden "
              f"-> false-alarm rate {false_alarm / e:.1%}  "
              f"(the annoyance number — high means wasted checker time)")
    o = obs_confirmed + obs_dismissed
    if o:
        print(f"Whole-case observations: {obs_confirmed} confirmed, "
              f"{obs_dismissed} dismissed -> precision {obs_confirmed / o:.1%}")
    loud = [(i, s[0], s[1]) for i, s in noisy.items() if s[0] > 0]
    if loud:
        loud.sort(key=lambda x: -x[1])
        print("\nNoisiest checkpoints (most overridden exceptions):")
        for item_id, fa, seen in loud[:10]:
            print(f"  {item_id}: {fa}/{seen} exceptions overridden")


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("init", "run", "agreement"):
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == "init":
        if len(sys.argv) < 3:
            print("usage: python eval_harness.py init <case_id> [case_id ...]")
            sys.exit(1)
        cmd_init(sys.argv[2:])
    elif cmd == "run":
        cmd_run()
    else:
        cmd_agreement()


if __name__ == "__main__":
    main()
