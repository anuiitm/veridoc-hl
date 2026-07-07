# CLAUDE.md — HL Document Verification Console (read this first)

This file is auto-loaded into every Claude Code session in this folder. It is
the single source of truth about what this project is, what is done, what is
not, and how to work on it. Keep it updated when the project changes.

## Who the user is, how to talk to them

Near-zero software-development background. Explain everything from zero, fully,
with no hidden complexity — no unexplained jargon, no "just run this". When
proposing changes, say WHY and what could go wrong.

## What this project is

A **home-loan pre-disbursement document verification assistant** being piloted
for **L&T Finance** (large Indian NBFC). Before a sanctioned home loan is
disbursed, a human "checker" verifies a folder of scanned PDFs (sanction
letter, legal & technical reports, loan agreement, affidavit, insurance, DRL,
RCU/FI reports, end-use declaration) against an operations checklist
(sections A–J; screenshots of the original sheet are in `screenshot/`, the
pricing policy PDF is in `Policy/`).

**This tool does the first pass**: Gemini reads every document, deterministic
Python rules + AI checks fill the checklist, and the console shows the checker
each verdict WITH ITS PROOF (page links, quoted snippets, the formula and the
verbatim values used). The checker accepts/declines every line.

**The non-negotiable philosophy: the AI proposes, a human decides
(maker-checker).** The AI never approves anything. Every learned improvement
must pass through a human. Never propose auto-accept or self-modifying loops.

## Hard constraints (do not violate)

- Runs ONLY on a **Vertex AI Workbench** instance with the libraries already
  installed there: fastapi, uvicorn, google-genai, google-cloud-documentai,
  PyJWT, argon2-cffi, SQLAlchemy, numpy, httpx etc. **No Cloud Run, no Cloud
  SQL, no new platforms** — the user has no access to provision them.
- Storage is **SQLite + on-disk cache**; concurrency is handled by per-case
  background jobs with shared in-memory snapshots. **Single uvicorn process by
  design** (no `--workers`) — the snapshot/job layer lives in process memory.
- Everything must **degrade gracefully**: no Gemini → checklist still renders
  with manual-review statuses; no Document AI → Gemini transcribes; one rule
  crashing → only that line degrades to manual review, never a 500.

## Architecture (the flow of one case)

```
data/<case_id>/*.pdf   (ANY filenames; combined multi-document PDFs allowed)
  └─ discover_documents (filename → canonical doc type, multi-doc aware);
     unrecognised/combined files go through Sort & split (pipeline/splitter.py):
     AI proposes page boundaries + types, human verifies/corrects, PyPDF2
     splits; original kept in _originals/ with an audit JSON
      └─ transcribe: Document AI OCR if configured, else Gemini  (cache/<sha256>.txt)
      └─ extract fields per doc type: Gemini multimodal            (content-hash cached)
          └─ deterministic rules:
               AUTO_DOC   (per-document: verdicts, blanks, KYC…)   evaluate.py
               AUTO_RECON (cross-document: names, property, amounts, LTV, insurance)  rules/reconciliation.py
               AUTO_POLICY(ROI & fees vs the L&T pricing grid)     rules/policy.py
               SIGNOFF    (per-page signature_points inventory; human authenticates)
               AI_CHECK   (admin-added checkpoints judged by Gemini w/ cited evidence) pipeline/ai_check.py
          └─ payload: case_summary + compliance (OTC/PDD) + checklist items,
             every computed verdict carrying a `calculation` proof block
  └─ decisions: append-only SQLite, reviewer = session identity, AI verdict snapshotted
  └─ whole-case AI review (on demand): pipeline/case_review.py → adjudicable observations
```

Key mechanics: per-case background compute (`pipeline/jobs.py`) keyed by a
stat-based fingerprint + checklist version — GET never runs extraction inline;
the UI polls a "processing" state. Checklist lives in SQLite
(`storage/checklist_store.py`), seeded AND seed-synced from `checklist.py`, so
new built-in checkpoints appear in existing databases on restart.

## File map

```
app.py / warm.py            thin entrypoints (uvicorn app:app · python warm.py)
smoke_test.py               60-check end-to-end test, no Gemini/data needed — run after ANY change
eval_harness.py             golden-set accuracy + human/AI agreement telemetry (see EVALUATION.md)
reset_admin.py              break-glass account reset from the server terminal (interactive)
hl_verifier/
  config.py                 ALL tunable thresholds, paths, model ids, doc keys/aliases
  checklist.py              built-in checklist SEED (DB is live source of truth)
  extraction.py             Gemini field extraction per doc type + transcript cache
  docai.py                  optional Document AI OCR layer (HL_DOCAI_PROCESSOR env)
  security.py               argon2/pbkdf2 hashing, HMAC session tokens, login throttle, RBAC deps
  models.py                 statuses, review actions, allowed-action maps
  api/app.py                all FastAPI routes (auth, users, checklist, cases, decisions)
  web/index.html            the whole console UI (single file)
  pipeline/
    evaluate.py             status derivation, auto-doc rules + _RULE_BASIS proofs,
                            case_summary, compliance(OTC/PDD), conditional applicability calc
    jobs.py                 background per-case compute + shared snapshots
    splitter.py             combined-PDF split: AI proposes boundaries, human verifies, PyPDF2 splits
    ai_check.py             Gemini-judged custom checkpoints (evidence-or-downgrade)
    case_review.py          whole-case AI review → adjudicable observations
    assistant.py            grounded "ask about this file" Q&A
  rules/
    reconciliation.py       cross-doc rules + Indian name/amount(+words)/address matching + calc proofs
    policy.py               ROI/fees vs the L&T pricing grid (grid transcribed in-code) + calc proofs
  storage/
    store.py                decisions (append-only)   users.py  users+audit   checklist_store.py  checklist+audit
```

## Current state (July 2026 — three upgrade rounds done, all tested)

1. **Auth & RBAC**: admin/checker roles, admin grants/revokes `can_edit_checklist`
   per user (revocation immediate), first admin bootstrapped from
   `HL_ADMIN_PASSWORD`, login throttle (5 fails → 5-min lock), HttpOnly cookie
   only for the read-only PDF route.
2. **Dynamic checklist**: DB-backed, add/edit/deactivate via UI with full audit;
   custom checkpoints run as `ai_check` (Gemini judges text+criteria against
   named docs; a pass WITHOUT cited evidence is downgraded to manual review).
3. **Whole-case AI review**: cross-document common-sense observations
   (severity/category/reasoning/evidence/recommendation), each one
   confirm/dismissable as a real decision (`AI:<obs_id>`), evidence-or-drop.
4. **Case summary header** (deterministic, every value page-linked) +
   **OTC/PDD compliance tracker** (sanction conditions + legal report's
   documents-to-collect; OTC = comply BEFORE disbursement, PDD = allowed after
   but tracked).
5. **Per-page signature inventory** (`signature_points`: page / party / kind /
   present per expected mark) replacing single booleans on sign-off docs.
6. **Form-completeness checks**: affidavit fully-filled (I4) + DRL blanks.
7. **Document AI OCR layer** (optional; set `HL_DOCAI_PROCESSOR`); Gemini keeps
   all vision judgement; automatic fallback; low-confidence pages flagged.
8. **Evaluation**: `eval_harness.py` (init/run/agreement) + EVALUATION.md
   (golden set, false-pass/false-alarm telemetry from decision snapshots,
   seeded-defect audits, pilot acceptance gates).
9. **Foolproof proofs**: every computed verdict shows its full working — the
   explicit formula with thresholds/tolerances (LTV = loan ÷ value × 100,
   review > 90%; amount match ±₹1; name match ≥60% core coverage @ 0.82 fuzz;
   ROI slab→window; PF% & fee caps), the verbatim printed value next to every
   parsed figure ("as printed: 'Rs. 45,00,000 (Forty Five Lakh Only)'"),
   a "How this was decided" basis on every auto checkpoint, and proven
   applicability arithmetic on conditional items (ticket vs ₹5 Cr).
10. **Sort & split — no naming convention required** (enterprise goal 2,
   DONE): cases may arrive as 1–3 arbitrarily named combined PDFs. Untyped
   upload ("Combined / several documents" option or POST /files), then the
   Sort & split panel: AI proposes page boundaries/types with quoted headings
   (`pipeline/splitter.py`), checker opens boundary pages, corrects, applies;
   PyPDF2 splits physically; original kept in `_originals/` + audit JSON;
   case re-evaluates automatically. Degrades to fully manual boundary entry
   without Gemini.
11. **First-run setup + proxy-proof auth**: no accounts → console shows a
   one-time "create first administrator" screen (POST /api/auth/setup, locked
   after any account exists); NO default password exists any more
   (HL_ADMIN_PASSWORD only for scripted installs); sign-in screen runs a
   connection self-check showing the resolved API base; `reset_admin.py` is
   the break-glass reset. CRITICAL LESSON (learned live, two rounds): the
   Workbench inverting proxy does not just STRIP `Authorization` headers — it
   can REPLACE them with Google's own token. So a bearer token that fails
   validation must FALL THROUGH to the HttpOnly `hl_session` cookie, which is
   a first-class credential on all routes (`security.require_user`), guarded
   against CSRF by SameSite=Lax + a required `X-Requested-With: hl-console`
   header on state-changing requests (the UI always sends it — `csrfGuard()`).
   Never design a header-only auth path for this deployment.
   `HL_AUTH_MODE=off` (env, same line as the uvicorn command) disables auth
   entirely as a TEST-ONLY mode: synthetic admin, no login screen, loud
   warnings server-side and in the UI chip. Never in a pilot — decisions
   would not be attributable.

## Checkpoint coverage — honest status

Fully automated with content rules: A1 A2 A4 A6 (FI/RCU/KYC verdicts), B1 B2
(title, encumbrance), C1 (valuation), D1 (end-use), E1 (DRL signed+filled),
G1 G2 G3 (sanction, insurance, lender-interest), I4 (affidavit filled),
P1 P2 (ROI & fees vs pricing grid), R1–R6 (cross-document reconciliation).
Sign-off items B5 C2 I1 I3: AI detects every expected mark per page; a human
authenticates — BY DESIGN never auto-passed. B7: conditional (≥ ₹5 Cr) with
proven applicability.

NOT automated, and why:
- **F1, H1, H5, J1 (SYSTEM)**: the data lives in LOS/Salesforce, not in the
  PDFs; no connector access from Workbench. They show "pending system data"
  honestly instead of guessing.
- **A5, E2, E15, I2, H6 (presence-only)**: no sample CIBIL/LOD/CERSAI/MITC/CAM
  documents were ever supplied, so no field spec or rules could be written.
  Once samples exist, add fields in extraction.py + a rule in evaluate.py.
- **Exact A–J wording**: checklist.py holds the structure + representative
  items (`# TODO-WORDING` markers), because the full sheet text was never
  provided. Missing lines can now be added THROUGH THE UI (ai_check mode)
  without code.

## Whole-case intelligence (beyond checkpoints)

Two layers, deliberately different: (1) **deterministic cross-checks R1–R6**
(names, property identity, amounts, LTV, insurance adequacy, conditions) —
auditable Python, always run; (2) **AI case review** (`case_review.py`) — Gemini
reads the ENTIRE dossier (all fields + findings + transcripts) and raises
cross-document, common-sense observations (dates out of order, figures that
don't hang together, identity inconsistencies). Observations without cited
evidence are dropped; max 12; each is a human decision. Its catch-rate is
MEASURED via seeded-defect audits (EVALUATION.md §3), never claimed from
anecdotes.

## Run it on Workbench (step by step)

```bash
cd <project folder>
export HL_DOCAI_PROCESSOR='projects/<p>/locations/<loc>/processors/<id>'   # optional OCR
# 1. put case PDFs at data/<case_id>/*.pdf — ANY names; combined files get
#    sorted & split in the console (typed names like sanction.pdf still work)
python smoke_test.py                # expect: 60/60 checks passed (no Gemini needed)
python warm.py                      # pre-extracts all cases; watch for per-doc errors
uvicorn app:app --host 0.0.0.0 --port 8080      # SINGLE process — never --workers
```

Open the console (on Workbench: `/proxy/<port>/` WITH the trailing slash; the
sign-in screen shows a connection self-check with the API base it resolved).
First run shows the one-time "create first administrator" screen — no env var
needed. Locked out: `python reset_admin.py <username>`.

Verify it is healthy: `GET /api/health` → `{"ok": true, "gemini": true, ...}`;
create users; open a case — summary, OTC/PDD panel and checklist should render
with page links that open the right PDF page. Re-run `python warm.py` after
pulling code changes (caches auto-invalidate on field-spec/checklist changes).
Quality is verified with `eval_harness.py` per EVALUATION.md — golden-set
precision after every prompt/model/OCR change, `agreement` telemetry monthly.

## Learning from mistakes (agreed approach — theory, partially built)

The model never self-modifies. The pilot's 20–30 checkers generate labels
automatically (every decision snapshots the AI verdict): false-pass = AI
verified + human declined (drive to 0); false-alarm = AI exception + human
overrode. Loop: `eval_harness.py agreement` finds the noisiest rules → human
tunes thresholds (config.py) / prompts (extraction.py) → `eval_harness.py run`
proves no regression on the golden set. Fine-tuning Gemini is a LAST resort
(needs thousands of labels). Worth building when asked: a "correct value"
input when a checker declines an extracted field.

## Known remaining work (not yet requested/built)

- Exact A–J sheet wording into the checklist (user action, via UI or checklist.py).
- Sample docs → real rules for cibil/lod/cersai/mitc/cam.
- Verification report export (PDF/Excel), cross-case dashboard, LOS/CIBIL
  connectors, golden-set labelling of real cases on Workbench.

## Documentation map

- `README.md` — technical overview, run commands, API examples, Document AI setup.
- `EVALUATION.md` — how correctness is measured + pilot acceptance gates.
- `finance.md` — plain-English domain explainer (what each checkpoint means).
- `agentic_ai.md` / `roadmap.md` — future-phase concepts & presentation material.
- `logic.md` and `improvement.md` were DELETED (July 2026): they described the
  pre-enterprise architecture and a mostly-shipped backlog; this file and
  README.md supersede them.
