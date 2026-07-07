# EVALUATION.md — how we know this system is right

A verification assistant is only useful if you can *prove* how often it is
right. "It looked correct in the demo" is not evidence. This document defines
the four measurements this project uses, how to run each one, and the
acceptance bars to clear before a real NBFC pilot. Everything here runs with
`eval_harness.py` (no new dependencies).

---

## 1. Extraction accuracy — the golden set

**Question answered:** of the values the AI pulls out of documents (names,
amounts, dates, verdicts), how many are actually correct?

**Method.** A *golden set* is a small collection of real cases where a human
has written down the true value of every field by reading the documents. The
harness then compares the AI's extraction against that ground truth.

```bash
# 1. generate a labels template pre-filled with the current extraction:
python eval_harness.py init case_01 case_02 case_03

# 2. A HUMAN opens labels/case_01.json next to the actual PDFs and corrects
#    every value. null = "truly not in the document". Delete keys you don't
#    want scored. This correction step is the whole point — do not skip it.

# 3. score:
python eval_harness.py run
```

**Metrics reported:**

- **precision** — of the fields the AI filled in, how many are right. This is
  the *trust* number: a checker clicking a green value is trusting precision.
- **recall** — of the fields truly present in the documents, how many the AI
  found. Low recall = more manual work, but it is *safe* (a null routes to a
  human).
- **wrong-value** count — the dangerous category: the AI asserted something
  incorrect. Every wrong-value on an amount or a name must be investigated.

**Comparison is tolerant by design** (amounts numerically, names by token
sets and fuzz, booleans by truthiness) so formatting differences don't count
as errors — only real disagreements do.

**How to use it:** run after EVERY change to prompts, models, or OCR
(including turning Document AI on). If precision drops, the change regressed
— revert or fix. This turns "I think the new prompt is better" into a number.

**Suggested bar before pilot:** ≥ 95% precision on the critical fields
(sanctioned amount, applicant name, valuation, ROI, sum assured), measured on
at least 20–30 labelled cases spanning good and bad scan quality.

---

## 2. Human/AI agreement — live telemetry (no labelling needed)

**Question answered:** when the AI proposed a verdict, did the checker agree?

Because every recorded decision snapshots the AI's verdict at that moment
(`ai_status_at_decision` in `review.db`), the decision store doubles as a
free, continuously growing evaluation set:

```bash
python eval_harness.py agreement
```

- **False-pass rate** — AI said *verified*, human **declined**. This is the
  safety-critical number: it estimates how often a fraudulent or wrong line
  would have slipped through if nobody looked. Target: as close to 0 as the
  sample allows; every false pass deserves a post-mortem (bad extraction? bad
  rule? bad threshold?).
- **False-alarm rate** — AI raised an *exception*, human **overrode**. This is
  the annoyance number: high values mean checkers waste time and, worse, learn
  to override reflexively (alarm fatigue). Target: < 30% early on, trending
  down as thresholds are tuned. The report lists the noisiest checkpoints so
  you know exactly which rule to tune.
- **Observation precision** — of the whole-case AI review's findings, the
  share the checker confirmed vs dismissed. This tells you whether the
  common-sense layer is finding real issues or inventing them.

**How to use it:** review monthly during pilot. It is the only metric that
keeps improving in coverage for free, and it directly reflects *your*
checkers on *your* documents.

---

## 3. Whole-case review spot-audit — seeded defects

**Question answered:** does the case-level reasoning actually catch the
cross-document tricks it claims to?

Golden labels can't cover "the valuation is dated after the sanction" style
issues, so audit it directly: take 5–10 clean cases and deliberately corrupt
copies of them — swap one document's applicant name, backdate the valuation,
lower the insurance cover below the loan, remove a co-applicant's signature
page. Run the AI case review on both the clean and corrupted versions and
record:

- **catch rate** — corrupted cases where the seeded defect appears in the
  observations (target: the defect classes you care about are caught
  consistently);
- **clean-case noise** — observations raised on the untouched originals
  (should be few and low-severity).

This is manual but small, and it is the only honest way to test the fraud
layer: never claim "catches fraud" from anecdotes.

---

## 4. Operational fitness — latency, cost, concurrency

**Question answered:** does it hold up in a real office?

- **Warm latency**: with the cache populated (`python warm.py`), opening a
  case must render in ~1–2 seconds (it serves from the snapshot).
- **Cold latency**: first-ever open of a new upload runs extraction in the
  background; the console shows "processing" and must stay responsive. Measure
  end-to-end minutes per case; that is your intake SLA.
- **Concurrency**: open the same cold case from many browser sessions at
  once; exactly ONE extraction should run (watch the logs), and every session
  should land on the same snapshot. Then have several users decide on
  different lines simultaneously; every decision must appear in
  `/api/cases/<id>/audit` exactly once.
- **Cost**: count Gemini/Document AI calls per case (cache hit rate matters
  most); re-running `warm.py` on an unchanged case should cost ~0.

---

## Pilot (UAT) protocol with the lender

1. **Parallel run.** For 30–50 live cases, checkers verify the traditional
   way AND with the tool. Compare: verdict differences (every one explained),
   time per case, and issues the tool caught that manual review missed (or
   vice versa).
2. **Acceptance gates.** Agree numbers up front, e.g.: zero unexplained false
   passes; extraction precision ≥ 95% on critical fields; median warm case
   load < 3s with 25 concurrent users; 100% of decisions attributable to a
   signed-in user in the audit trail.
3. **Feedback loop.** Every human override during the pilot is a labelled
   data point — feed the noisy checkpoints back into rule thresholds
   (`config.py`) and prompt wording, then re-run `eval_harness.py run` to
   confirm no regression.

## Cadence

| When                        | What to run                          |
|-----------------------------|--------------------------------------|
| After any prompt/model change | `eval_harness.py run` (golden set) |
| Monthly during pilot        | `eval_harness.py agreement`          |
| Before each release          | seeded-defect spot-audit (section 3) |
| Once per environment        | concurrency + latency drill (section 4) |
