# HL Document Verification Console

An assistant that reads a Home Loan file's documents with Gemini (multimodal,
standing in for Document AI), reconciles values across them, and presents a
maker-checker review surface where a human adjudicates every line. Runs on a
Vertex AI Workbench instance. The backend is powered by FastAPI/uvicorn and the front-end is a React + Vite application.

> Status: complete (engine, API, and review console). A syntax pass
> (`python -m compileall hl_verifier`) before first run is advisable.

**Docs:** [CLAUDE.md](CLAUDE.md) is the master project-context file (state,
constraints, coverage, run steps — read it first); [finance.md](finance.md)
explains *what* each check means for a zero-finance
reader; [agentic_ai.md](agentic_ai.md) teaches agentic AI and the
framework options; [roadmap.md](roadmap.md) is the detailed phase-by-phase plan
(what each future phase builds, taught from scratch, with how to present it);
[EVALUATION.md](EVALUATION.md) defines how the system's correctness is MEASURED
(golden-set accuracy, human/AI agreement telemetry, seeded-defect audits, ops
drills) and the acceptance bars for a pilot — run via `eval_harness.py`.

**In this build:** beyond presence/sign-off/reconciliation, the tool now also
(1) checks **interest rate and fees against the lender's published pricing grid**
(section P) and shows the **calculation + the quoted policy clause** as proof;
(2) reads the **KYC verification results (Aadhaar / PAN / bank statement) out of the
RCU report** rather than just noting the report exists (A6); (3) matches **names and
property identity tolerantly** — OCR/honorific/initial variants and co-applicants no
longer trip a false mismatch, while a genuinely different name/plot still does; and
(4) uses **keyword-first hybrid search** (exact word matches lead; semantic fills in).
All tunable numbers live in [hl_verifier/config.py](hl_verifier/config.py).

**Enterprise-readiness pass (July 2026):** four upgrades toward NBFC pilot testing —

1. **Sign-in + roles (RBAC).** Every screen and API call now requires login.
   Roles: `admin` (manages users, grants/revokes powers) and `checker` (reviews
   cases). Reviewer identity on every decision comes from the **session, not a
   text box**, so the audit trail is trustworthy. Passwords are argon2-hashed;
   admin actions are audited (`user_audit`). On first run the console shows a
   **one-time "create the first administrator" screen** — no environment
   variable, no default password (setting `HL_ADMIN_PASSWORD` still works for
   scripted installs). Locked out? `python reset_admin.py <username>` from the
   server terminal resets any account interactively.
2. **Dynamic checklist.** The checklist lives in the database, seeded once from
   the built-in list. Users the admin has permitted (`can_edit_checklist`) can
   add / edit / deactivate / reactivate checkpoints from the console — nothing
   is hard-deleted, every change is audited, and a version bump re-evaluates
   every case automatically. New checkpoints need no code: an **AI-evaluated**
   checkpoint (mode `ai_check`) is judged by Gemini against the documents you
   pick, with mandatory page-level evidence; anything unclear routes to a human.
3. **Whole-case AI review.** One click runs a cross-document, common-sense
   fraud review over the ENTIRE case (dates out of order, figures that don't
   hang together, near-miss identities, same third party in independent roles…).
   Each observation carries severity + reasoning + cited evidence, and the
   checker adjudicates it exactly like a checklist line (decisions land in the
   same append-only store as `AI:<obs_id>`). The same call writes the **case
   narrative** shown at the top.
4. **Case-at-a-glance + concurrency.** A summary header (applicant,
   co-applicants, product, amount, ROI, tenure, property, valuation, computed
   LTV, insurance…) with every value linked to its source page. And evaluation
   no longer runs inside the GET request: a per-case background job computes
   each file-set ONCE and all users share the snapshot (`pipeline/jobs.py`), so
   ~30 concurrent reviewers do not stampede Gemini or hang the console.

**Verification-depth & ops pass (July 2026, second round):**

- **OTC / PDD compliance tracker.** Right under the case summary: every
  requirement from the sanction letter's conditions AND the legal report's
  "documents to collect" list, tagged OTC (must be complied with *before*
  disbursement) or PDD (post-disbursement documents), each row linked to the
  page that demands it.
- **Per-page signature checking.** Sign-off documents no longer collapse to
  one boolean. Extraction returns a `signature_points` inventory — every page
  where a signature / initials / seal / thumb impression is expected, who
  should sign, and whether the mark is visibly made — and the console renders
  it as a table with detected/missing per row. A loan agreement missing one
  page-7 initial is now visible instead of averaged away.
- **Form-completeness checks.** New built-in checkpoint **I4** verifies the
  affidavit is actually *filled in* (no blank underscores, deponent details,
  execution date, stamp value); the DRL rule now also flags unfilled blanks.
  New built-in checkpoints ship as code and are **seed-synced** into existing
  databases on restart — no data wipe needed.
- **Document AI OCR layer** (`hl_verifier/docai.py`, optional): when a
  processor is configured, Document AI does the OCR (deterministic, per-page
  confidence, cheap per page) and Gemini keeps the vision-dependent judgement
  (signatures, seals, blanks). Falls back to Gemini transcription
  automatically. See "Document AI" below.
- **Evaluation harness** (`eval_harness.py` + [EVALUATION.md](EVALUATION.md)):
  golden-set extraction accuracy, live human/AI agreement telemetry
  (false-pass and false-alarm rates straight from the decision store), and a
  pilot acceptance protocol.
- **Fault-proofing:** any rule crashing on malformed model output degrades
  that ONE line to manual review (never a 500); unhandled server errors return
  clean JSON and log the traceback server-side; login is brute-force throttled
  (5 failures → 5-minute lock); `GET /api/health` reports Gemini/Document AI
  availability for monitoring; per-case document count is capped.
- **Sort & split + first-run setup (July 2026, fourth round).** **No naming
  convention is required any more**: a case can arrive as one, two or three
  arbitrarily named PDFs holding every document back to back. Upload them as
  "Combined / several documents" (or drop them in the case folder under any
  name); the documents panel shows a **Sort & split** block — the AI proposes
  the page boundaries and types with the quoted heading it relied on, the
  checker opens each boundary page, corrects anything wrong, and applies; the
  file is physically split with PyPDF2 (already on the Workbench) and the
  original is kept under `_originals/` with an audit JSON. Degrades cleanly:
  without Gemini the checker defines boundaries manually in the same UI.
  Login was also made Workbench-proxy-proof: the inverting proxy **strips
  Authorization headers**, so the session cookie is a first-class credential
  on every route (CSRF-guarded by SameSite=Lax + a required
  `X-Requested-With` header on writes), the sign-in screen runs a connection
  self-check, and the first admin is created via a **one-time setup screen**
  instead of an environment variable (`reset_admin.py` = break-glass).
- **Foolproof proofs (July 2026, third round).** Every computed verdict now
  shows its full working so a checker can redo it by hand: each calculation
  block states the **explicit rule/formula with its thresholds and tolerances**
  (e.g. `LTV = loan ÷ market value × 100, review if > 90%`; name match ≥ 60%
  core coverage at ≥ 0.82 token similarity; amount match tolerance ±₹1), and
  each input shows the **verbatim printed value** ("as printed: 'Rs. 45,00,000
  (Forty Five Lakh Only)'") next to the parsed figure so the parse itself is
  checkable. Every auto checkpoint carries a **"How this was decided"** basis
  (the plain-words decision logic + the raw field it read); conditional items
  prove their applicability arithmetic (ticket vs the ₹5 Cr trigger) instead of
  silently skipping; the case-summary LTV shows the division, not just the
  percentage.

## File structure

The code is a Python package, `hl_verifier/`, grouped by responsibility. Two thin
shims at the project root keep the Workbench run commands unchanged.

```
app.py                     thin entrypoint -> hl_verifier.api.app:app   (so `uvicorn app:app` still works)
warm.py                    thin entrypoint -> hl_verifier.warm          (so `python warm.py` still works)

smoke_test.py              60-check end-to-end test (no Gemini/data needed) — run after any change
eval_harness.py            golden-set accuracy + human/AI agreement telemetry (see EVALUATION.md)
reset_admin.py             break-glass account reset from the server terminal (interactive password)

hl_verifier/
  config.py                settings: paths, Vertex/Gemini ids, auth, document keys + aliases, ALL tunable thresholds
  models.py                status enum, reviewer actions, adaptive action map, decision record
  checklist.py             the built-in A–J + P + R checklist (SEED for the dynamic checklist table)
  security.py              password hashing (argon2, pbkdf2 fallback), signed session tokens, RBAC deps, login throttle
  docai.py                 OPTIONAL Document AI OCR layer (per-page confidence; Gemini fallback)
  extraction.py            google-genai calls (extract + transcribe + classify + embed), caching, retry/timeout
  rules/
    reconciliation.py      cross-document rules + Indian name / amount(+in words) / address matching + calculation blocks
    policy.py              pricing-grid checks (interest rate, fees) vs the L&T grid, with calculation + quoted proof
  pipeline/
    evaluate.py            discovery + per-document rules; composes checklist + extractions + rules + case summary
    ai_check.py            AI-evaluated custom checkpoints (dynamic checklist items, evidence-grounded)
    case_review.py         whole-case common-sense/fraud review + case narrative (adjudicable observations)
    jobs.py                per-case background computation + shared snapshots (the 30-users concurrency layer)
    splitter.py            combined-PDF splitting: AI proposes page boundaries, human verifies, PyPDF2 splits
    indexing.py            transcribe -> chunk -> embed -> store; KEYWORD-FIRST hybrid search over a case
    assistant.py           grounded Q&A over one case (Tier-1 RAG)
  storage/
    store.py               SQLite append-only decision/audit store
    users.py               user accounts, roles, checklist-edit permission, admin audit
    checklist_store.py     the LIVE checklist table + change audit + version counter
    vectorstore.py         SQLite + numpy vector store (embedded passages, cosine search)
  api/
    app.py                 FastAPI routes (auth, admin, checklist CRUD, evaluate, decisions, case review, search)

frontend/
  package.json             Node dependencies
  vite.config.js           Vite configuration
  src/
    App.jsx                Main React Router and Role-Based Routing
    Login.jsx              Authentication screen
    AdminPortal.jsx        Super Admin, Maker, Approver, and Applier role views
    UserPortal.jsx         Verifier view for adjudicating cases
    ...


# docs at the project root:
CLAUDE.md  README.md  finance.md  agentic_ai.md  roadmap.md  EVALUATION.md
Policy/                    the lender's pricing grid PDF (input to policy.py)

# created at runtime (at the PROJECT ROOT, not inside the package):
cache/                     extracted JSON + plain-text transcripts per document, keyed by file hash
review.db                  SQLite decisions/audit
vectors.db                 SQLite vector store (embedded passages for search)
data/                      YOUR input — see "Adding a case"
```

## Document AI (optional, recommended now that access exists)

Division of labour: **Document AI does the OCR, Gemini keeps the judgement.**
Document AI is a dedicated OCR engine — deterministic (same scan → same text),
with a per-page confidence score, billed cheaply per page. Its text becomes the
transcript behind search, AI-evaluated checkpoints and the whole-case review.
Field extraction stays Gemini-multimodal because "is this signature actually
made", "is there a seal", "is this blank filled" need *vision*, which an OCR
text layer cannot answer.

Setup: create an **OCR processor** (Document AI console), then set either

```bash
export HL_DOCAI_PROCESSOR="projects/<p>/locations/<l>/processors/<id>"
# or the parts:
export HL_DOCAI_PROJECT=<project> HL_DOCAI_LOCATION=us HL_DOCAI_PROCESSOR_ID=<id>
```

Behaviour: transcription tries Document AI first and falls back to Gemini on
ANY failure (not configured, online page limit on very long documents,
transient errors) — the system runs identically without it. Pages whose mean
OCR confidence is poor are flagged in the transcript so bad scans surface
instead of being silently mis-read. `GET /api/health` shows whether it is
active. To re-OCR existing cases with Document AI, delete the cached `.txt`
transcripts in `cache/` and re-run `python warm.py`.

Worth it? Yes, for three concrete reasons: (1) transcript quality and
*stability* on faint/skewed scans directly improves search and the reasoning
layers' grounding; (2) per-page confidence gives an honest "this page is
unreadable" signal; (3) OCR pricing per page is far cheaper than long Gemini
transcription calls. Measure the claim yourself: run `eval_harness.py run`
before and after enabling it.

## What you MUST confirm before running

These are environment-specific and are the most likely cause of a first-run
failure. Set them as environment variables or edit `config.py`:

- `GCP_PROJECT` — your project id (often inferred on Workbench, but read
  explicitly here so failures are loud).
- `GCP_LOCATION` — defaults to `us-central1`.
- `GEMINI_MODEL` — defaults to `gemini-2.5-flash`. Confirm the exact model
  enabled in your project.
- `HL_EMBED_MODEL` — defaults to `text-embedding-005`, used for the search
  index. Confirm it is enabled in your project.
- Model calls use the `google-genai` SDK (installed) via a Vertex client
  (`genai.Client(vertexai=True, ...)`), isolated in `extraction.py`
  (`_gen`, `transcribe_sync`, `embed_texts`).

## Adding a case

Two ways:

1. **Upload in the UI (primary).** Click "New case" and add the PDF documents.
   Each file's document type is **detected automatically** (Gemini classifies the
   content via `POST /api/classify`); the detected type is pre-selected for you to
   confirm or correct before starting — you are never required to know the type up
   front. Files are then uploaded as multipart form data (one request per file,
   using `python-multipart`) and stored as `<doc_key>.pdf` under a generated case
   folder. Types you do not upload show as missing on the checklist.

2. **Pre-place folders.** Drop files under `DATA_DIR/<case_id>/`:

```
data/
  case_01/
    technical.pdf
    legal.pdf
    sanction.pdf
    ...
```

Filenames are matched to document types via `config.FILENAME_ALIASES`
(case-insensitive, punctuation ignored). Files that don't match are reported as
"unrecognised" rather than guessed at. Document types referenced by the
checklist but not present resolve to `document_missing`.

**Multiple documents of the same type.** A case can hold more than one document
of a type (e.g. a main *and* a supplementary loan agreement). The UI lets you
upload several files of the same type; on disk the first is `<type>.pdf` and the
rest are `<type>__2.pdf`, `<type>__3.pdf`, … (use the same `__N` convention when
pre-placing). Each physical document is classified, extracted and OCR-indexed
separately, then **merged per type** for the checklist: a field is taken as found
if *any* document of that type supplies it (highest-confidence value wins), and
each value's evidence link opens the specific PDF it came from. A single document
per type behaves exactly as before.

## Run

Run from the **project root** (the folder containing `app.py` and `hl_verifier/`):

```bash
# 0. install backend requirements
pip install -r requirements.txt

# 1. install frontend requirements
cd frontend && npm install && cd ..

# 2. sanity first — no Gemini, no data, a throwaway temp dir; must end 60/60:
python backend/smoke_test.py

# 3. (once, before a demo) populate the extraction cache so the live run is instant.
#    This is the step that actually calls Gemini. Also seeds the dynamic checklist.
python backend/warm.py

# 4. start the API (Backend)
cd backend
uvicorn hl_verifier.api.app:app --host 0.0.0.0 --port 8000 &

# 5. start the Frontend (Vite)
cd frontend
npm run dev
```

**First sign-in:** open the Vite frontend URL (`http://localhost:5170`). With no accounts yet, it shows a one-time
"create the first administrator" screen (no `export`, no default password).
The sign-in screen also runs a connection self-check and shows the API base it
resolved — useful behind the Workbench proxy (`/proxy/<port>/`, keep the
trailing slash). Locked out later? `python reset_admin.py <username>`.

**Behind the Workbench proxy** the session rides on an HttpOnly cookie (the
proxy strips/replaces `Authorization` headers; a bearer that fails validation
falls through to the cookie automatically). If sign-in is ever in the way
while testing, run with auth disabled — TEST ONLY, everything runs as admin:

```bash
HL_AUTH_MODE=off uvicorn app:app --host 0.0.0.0 --port 8085
```

(One line, so the variable definitely reaches the process. The UI shows a red
"AUTH OFF — test mode" chip; never use this in a pilot.)

`warm.py` also initialises the SQLite decision database (`review.db`), the
user table and the dynamic checklist table.

Then open the frontend console in a browser. On a Workbench instance use the proxy URL
(e.g. forward port 5170), or browse to `http://localhost:5170/`. **Sign in as
`admin`**, change the password (top-right "Password"), create checker accounts
under "Users", and grant checklist-edit permission to whoever should manage
checkpoints. Reviewers sign in with their own accounts; every decision is
recorded under the signed-in identity.

## How to verify the results

Work out=>in: confirm the plumbing, then confirm the extraction is actually
correct, then confirm decisions persist.

**1. Plumbing (works even before Gemini is wired).** With empty/failed
extraction, the app still boots and is honest about it: `GET /api/cases` lists
your folders, `GET /api/cases/<id>` returns the checklist, document presence is
correct, missing documents show as `document_missing`, and lines that needed a
document fall back to `manual_review` rather than crashing. If this works, your
routing, file discovery, and the checklist config are sound.

```bash
# sign in once and keep the token
TOKEN=$(curl -s -X POST localhost:8080/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"<your password>"}' | python -c "import sys,json;print(json.load(sys.stdin)['token'])")

curl -s -H "Authorization: Bearer $TOKEN" localhost:8080/api/cases | python -m json.tool
curl -s -H "Authorization: Bearer $TOKEN" localhost:8080/api/cases/case_01 | python -m json.tool | less
```

**2. Extraction quality (the real test).** After `warm.py`, its per-document
line prints how many fields it populated — a quick first signal. Then verify
field-by-field in the console, which is built precisely for this: every
extracted value carries a page number and a verbatim snippet, and the "p.N"
links open that document inline at that page. Click through a few values
(borrower name, sanctioned amount, survey number) and confirm the value matches
what is actually on the page. This spot-check loop is the verification mechanism
— do not trust a green line you have not traced to its source. Anything the
model was unsure of is flagged "low confidence" and pushed into Needs attention,
so start there.

**3. Reconciliation behaves.** Open the Cross-document reconciliation panel and
confirm the side-by-side values are the ones you'd compare by hand, and that a
genuine mismatch (e.g. name spelled differently on one document) is flagged as
an Exception rather than passed. A missing document should produce "cannot
reconcile, missing X", never a fabricated mismatch.

**4. Decisions persist and audit correctly.** Record a decision in the UI (or
via curl), reload the case, and confirm it is still shown against that line and
that the completion count moved. Then check the append-only audit:

```bash
# record a decision (the reviewer is whoever the token belongs to)
curl -s -X POST localhost:8080/api/cases/case_01/decision \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"item_id":"R1","action":"accept","note":"checked"}' | python -m json.tool

# read the full history (every decision, newest first, with the AI verdict captured at the time)
curl -s -H "Authorization: Bearer $TOKEN" \
  "localhost:8080/api/cases/case_01/audit" | python -m json.tool
```

Deciding the same line again appends a new row (latest wins) — the history is
never overwritten. An action that doesn't fit the line's status (e.g. `accept`
on a `document_missing` line) is rejected with the list of allowed actions,
which you can confirm by sending a deliberately wrong action.

## API

All routes below except `POST /api/auth/login` (and the console page itself)
require `Authorization: Bearer <token>`. The PDF-serving route also accepts the
HttpOnly session cookie set at login (for the in-console viewer iframe).

Auth & admin:

- `POST /api/auth/login` — `{username, password}` → `{token, user}` (+ cookie).
- `GET  /api/auth/me` — the signed-in user. `POST /api/auth/change-password`.
- `GET/POST /api/admin/users` — list / create users (admin only).
- `POST /api/admin/users/{u}/permission` — grant/revoke `can_edit_checklist`.
- `POST /api/admin/users/{u}/active`, `POST /api/admin/users/{u}/password`,
  `GET /api/admin/audit` — deactivate/reactivate, reset password, admin audit.

Dynamic checklist:

- `GET  /api/checklist` — all items + version (+ whether YOU may edit).
- `POST /api/checklist` — add a checkpoint (`ai_check` or `manual`); permission-gated.
- `PATCH /api/checklist/{id}` — edit wording/criteria (docs too, for custom items).
- `POST /api/checklist/{id}/active` — deactivate/reactivate (never hard-deletes).
- `GET  /api/checklist/audit` — append-only change history.

Cases:

- `GET  /api/cases` — list case ids.
- `GET  /api/doc-types` — document types and their labels (for the upload UI).
- `POST /api/cases` — create a new empty case; returns a generated `case_id`.
- `POST /api/cases/{case_id}/files/{doc_key}` — upload one document as the raw
  request body (Content-Type `application/pdf`); stored as `<doc_key>.pdf`.
  Validated for PDF signature and size.
- `GET  /api/cases/{case_id}` — full evaluation: checklist lines with AI status,
  finding, confidence, evidence (doc/page/snippet), the latest reviewer
  decision, the case-at-a-glance summary, the cached whole-case AI review, plus
  document presence. Lines are returned exception-first. While a new file set
  is still being computed this returns `{"state": "processing"}` immediately
  (the console polls); it never blocks the request on extraction.
- `POST /api/cases/{case_id}/case-review` — run/refresh the whole-case AI
  review (`?force=true` to re-run); cached per document set + checklist version.
- `POST /api/cases/{case_id}/retry` — clear a failed computation and recompute.
- `GET  /api/cases/{case_id}/document/{doc_key}` — serves the PDF inline; open
  with `#page=N` to jump to the evidence page.
- `POST /api/cases/{case_id}/decision` — body `{item_id, action, note?}`. The
  reviewer is the SIGNED-IN USER (never taken from the body). The action is
  validated against the line's current AI status; the AI verdict and evidence
  are snapshotted into the audit row. Item ids `AI:<obs_id>` adjudicate
  whole-case AI observations through the same store.
- `POST /api/cases/{case_id}/accept-auto-verified` — endorses every still-open
  auto-verified line in one step (as the signed-in user).
- `GET  /api/cases/{case_id}/audit` — full append-only decision history.
- `POST /api/cases/{case_id}/index` — build/rebuild the semantic search index
  (cheap if already built; `?force=true` to rebuild).
- `GET  /api/cases/{case_id}/search?q=...` — semantic search over the document
  text; returns passages with `doc_key`, `page`, score, and snippet.

## Storage (why two stores)

Two different jobs, hence two stores:

- **`review.db` (SQLite, relational).** The maker-checker decision/audit trail —
  append-only rows queried by case and item, with the AI's verdict snapshotted
  at decision time. This is core to verification. SQLite is standard library, so
  no install.
- **`vectors.db` (SQLite + numpy, vector store).** Embedded document passages for
  semantic search — a nearest-neighbour access pattern, not relational. There is
  no dedicated vector DB in the environment (no FAISS/Chroma/Qdrant/pgvector), so
  it is implemented as a SQLite table of float32 vectors with brute-force cosine
  in numpy; at a few hundred passages per case this is instant and swappable for
  a managed vector DB later.

The split into two files is a soft choice (separation and different rebuild
lifecycles); they could be two tables in one file. The vector store is **not
required** for verification or the review UI — it only powers "Search this file"
and can be removed without affecting the verification path.

## Status model (maker-checker)

The AI proposes a `VerificationStatus`; the human adjudicates with a
`ReviewAction`. The two are never conflated. Sign/seal/notary lines are
detection-only (`needs_signoff`) — the AI locates the mark and page, the human
authenticates. Actions offered adapt to the status (see `models.ALLOWED_ACTIONS`).

## What is stubbed / needs your input

- **Exact checklist wording and pass/fail criteria.** `checklist.py` reconstructs
  the A–J structure and document mapping we discussed, with representative line
  text. Replace `text` with your exact sheet wording and confirm each `rule`
  against your real acceptance criteria. Lines marked `# TODO-WORDING` are
  placeholders.
- **System-data lines (sections F, H, J and parts of D)** resolve to
  `pending_system` until LOS/Salesforce/CAM access lands. They are wired so they
  light up with no rework once data is available.
- **Large files.** Vertex inline-data has a size ceiling (`INLINE_MAX_BYTES`).
  Files above it are reported as an explicit error; GCS staging is not
  implemented.

## The console

`static/index.html` is a single dependency-free file (system fonts, no CDN, no
framework — deliberate, since the browser may sit behind a locked-down network).
It is exception-first: a Needs-attention group at the top, Pending-system and
Verified groups collapsed below. It has a per-check cross-document reconciliation
panel with source links, an OTC/PDD readiness meter, adaptive maker-checker
buttons per line, an "Accept all auto-verified" bulk action, an evidence drawer
that opens a document inline at the cited page, keyboard navigation
(`j`/`k` to move, `a`/`d` to accept/decline, `o` to open evidence, `Esc` to
close the drawer), a live "N of M reviewed" tracker, and the "New case" upload
flow described above.

The input documents are scanned PDFs, so evidence viewing is page jump plus the
verbatim snippet (which works on scans); in-document text highlighting is not
applicable without a text layer and is intentionally omitted. Browser PDF
viewers still navigate to the cited page for scans.

## Known limitations (be honest with the room)

- Gemini extraction here is demo-grade, not production-grade — this is precisely
  the argument for granting Document AI. Field extraction can miss or
  misread; the snippet + page on each field, and the confidence gate that forces
  low-confidence results to a human, are the guardrails.
- Reconciliation favours flagging for human review over silently passing.
  Amounts written only in words, names with heavy variation, and addresses with
  no shared survey number are routed to a human rather than auto-judged.
- Inputs are medium-quality scans, so OCR-style misreads are expected — faint
  stamps, skew, and handwriting are the usual culprits. The model is told to mark
  unclear text as low confidence (which forces a human look), and every value is
  traceable to its page, but spot-checking the flagged lines matters more here
  than on clean digital PDFs.
