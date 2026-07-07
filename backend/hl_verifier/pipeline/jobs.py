"""
Concurrency layer: one computation per case, shared by every user.

The problem this solves: evaluation (extraction + rules + AI checkpoints) can
take minutes on a cold case, and it used to run INSIDE the GET request. With
30 checkers working at once that means long-hanging requests and, worse, the
same expensive work kicked off many times in parallel (a "thundering herd" —
30 tabs opening the same case would have started 30 extractions).

Design (single asyncio process — no extra infrastructure needed):

- A per-case FINGERPRINT (file names + sizes + mtimes + the checklist version)
  identifies what an evaluation was computed from. Uploading a document or
  editing the checklist changes the fingerprint, which invalidates the snapshot
  automatically — no explicit cache-busting calls anywhere.
- An in-memory SNAPSHOT holds the latest computed payload per case. A GET whose
  fingerprint matches returns a copy instantly (decisions are merged per
  request — they are live data, never cached).
- If there is no valid snapshot, ONE background task per case computes it
  (guarded by a per-case task registry) and the GET returns
  {"state": "processing"} immediately; the console polls. However many users
  open the case, exactly one computation runs.

Gemini call volume stays bounded by extraction's own semaphore
(config.MAX_CONCURRENCY), so 30 users cannot stampede the model quota either.

Why in-memory is acceptable here: the snapshot is a pure cache — every input
(files, extraction cache, decisions, checklist) lives on disk, so a restart
loses nothing but a little warm-up time. Run the server as ONE process
(uvicorn's default); this registry is per-process by design.
"""
from __future__ import annotations

import asyncio
import copy
from datetime import datetime, timezone, timedelta

IST = timezone(timedelta(hours=5, minutes=30))
from typing import Optional

from hl_verifier import config
from hl_verifier.storage import checklist_store
from hl_verifier.pipeline.evaluate import (attach_decisions, compute_case,
                                           discover_documents)

# case_id -> {"fingerprint", "payload", "computed_at"} — successful computes only
_snapshots: dict[str, dict] = {}
# case_id -> {"fingerprint", "error", "at"} — last failure, so we don't hot-loop
_failures: dict[str, dict] = {}
# case_id -> running asyncio.Task
_tasks: dict[str, asyncio.Task] = {}

_MAX_SNAPSHOTS = 200  # plenty for a review team's working set


def _now() -> str:
    return datetime.now(IST).isoformat()


def _fingerprint(case_id: str) -> str:
    """Cheap identity of the evaluation inputs. stat()-based (no file reads) so
    it can run on every request: name+size+mtime per PDF + checklist version."""
    parts: list[str] = [f"clv={checklist_store.version()}"]
    case_dir = config.DATA_DIR / case_id
    if case_dir.is_dir():
        for p in sorted(case_dir.iterdir()):
            if p.is_file() and p.suffix.lower() == ".pdf":
                try:
                    st = p.stat()
                    parts.append(f"{p.name}:{st.st_size}:{st.st_mtime_ns}")
                except OSError:
                    parts.append(f"{p.name}:unstattable")
    return "|".join(parts)


def _trim() -> None:
    while len(_snapshots) > _MAX_SNAPSHOTS:
        oldest = min(_snapshots, key=lambda k: _snapshots[k]["computed_at"])
        _snapshots.pop(oldest, None)


async def _compute(case_id: str, fingerprint: str, api_key: Optional[str] = None) -> None:
    try:
        payload = await compute_case(case_id, use_cache=True, api_key=api_key)
        _snapshots[case_id] = {"fingerprint": fingerprint, "payload": payload,
                               "computed_at": _now()}
        _failures.pop(case_id, None)
        _trim()
    except Exception as exc:  # compute_case degrades internally; this is a net
        _failures[case_id] = {"fingerprint": fingerprint,
                              "error": f"{type(exc).__name__}: {exc}",
                              "at": _now()}
    finally:
        _tasks.pop(case_id, None)


def _ensure_task(case_id: str, fingerprint: str, api_key: Optional[str] = None) -> None:
    task = _tasks.get(case_id)
    if task is not None and not task.done():
        return  # one computation per case, however many users are waiting
    _tasks[case_id] = asyncio.get_running_loop().create_task(
        _compute(case_id, fingerprint, api_key))


async def get_case(case_id: str, api_key: Optional[str] = None) -> dict:
    """The console's main read. Returns either
    {"state": "ready", ...full evaluation with live decisions...} or
    {"state": "processing"|"error", "case_id", "documents_present", ...} —
    always quickly; never blocks on extraction."""
    fp = _fingerprint(case_id)

    snap = _snapshots.get(case_id)
    if snap is not None and snap["fingerprint"] == fp:
        # Copy before merging decisions: concurrent requests must not mutate
        # the shared snapshot.
        payload = copy.deepcopy(snap["payload"])
        payload["state"] = "ready"
        payload["computed_at"] = snap["computed_at"]
        return attach_decisions(payload)

    fail = _failures.get(case_id)
    if fail is not None and fail["fingerprint"] == fp \
            and case_id not in _tasks:
        return {"state": "error", "case_id": case_id, "error": fail["error"],
                "failed_at": fail["at"]}

    _ensure_task(case_id, fp, api_key)
    id_to_path, unknown = discover_documents(case_id)
    return {
        "state": "processing",
        "case_id": case_id,
        "documents_present": sorted({d.split("__", 1)[0] for d in id_to_path}),
        "documents_unrecognised": unknown,
    }


async def get_ready_case(case_id: str, api_key: Optional[str] = None) -> Optional[dict]:
    """Ready payload or None (used by write paths that need the item list —
    they refuse politely while the case is still computing)."""
    result = await get_case(case_id, api_key)
    return result if result.get("state") == "ready" else None


def retry(case_id: str) -> None:
    """Forget a failed attempt so the next GET recomputes."""
    _failures.pop(case_id, None)
    _snapshots.pop(case_id, None)
