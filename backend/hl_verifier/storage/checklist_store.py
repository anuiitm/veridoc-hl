"""
Dynamic checklist store (SQLite).

The checklist used to be a hardcoded Python list. It is now a database table:

- On first run the built-in list (checklist.CHECKLIST) is SEEDED into
  `checklist_items` (marked builtin=1). From then on the database is the live
  source of truth the evaluator reads.
- Authorised users (admin, or a checker the admin has granted
  `can_edit_checklist`) can ADD new checkpoints, EDIT wording/criteria, and
  DEACTIVATE / REACTIVATE any checkpoint. Built-in items keep their
  deterministic rule and can only have their wording/criteria/active flag
  changed — their mode/rule is code, not data. Custom items are evaluated by
  the AI (mode ai_check) or routed straight to a human (mode manual).
- Nothing is ever hard-deleted: removal is `active=0`, and every change writes
  an append-only `checklist_audit` row (who, when, before, after). Past
  decisions therefore always refer to a checkpoint that still exists.
- A monotonically increasing VERSION number bumps on every change; the
  evaluation cache uses it so an edited checklist re-evaluates immediately.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone, timedelta

IST = timezone(timedelta(hours=5, minutes=30))
from typing import Optional

from hl_verifier import config
from hl_verifier.checklist import CHECKLIST, ChecklistItem, EvalMode

_WRITE_LOCK = threading.Lock()

# Modes a NON-programmer may assign to a new custom checkpoint.
CUSTOM_MODES = (EvalMode.AI_CHECK.value, EvalMode.MANUAL.value)


def _now() -> str:
    return datetime.now(IST).isoformat()


def _connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(config.DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_checklist() -> None:
    """Create tables and seed the built-in checklist once."""
    with _WRITE_LOCK:
        conn = _connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS checklist_items (
                    item_id TEXT PRIMARY KEY,
                    section TEXT NOT NULL,
                    text TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    source_doc TEXT,
                    recon_docs TEXT,          -- JSON array of doc keys
                    rule TEXT,
                    condition_flag TEXT,
                    inner_mode TEXT,
                    inner_rule TEXT,
                    criteria TEXT,            -- AI_CHECK pass/fail guidance
                    builtin INTEGER NOT NULL DEFAULT 0,
                    active INTEGER NOT NULL DEFAULT 1,
                    position INTEGER NOT NULL DEFAULT 0,
                    created_by TEXT, created_at TEXT,
                    updated_by TEXT, updated_at TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS checklist_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    item_id TEXT NOT NULL,
                    action TEXT NOT NULL,      -- add / edit / deactivate / reactivate
                    actor TEXT NOT NULL,
                    at TEXT NOT NULL,
                    before_json TEXT,
                    after_json TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS checklist_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "INSERT OR IGNORE INTO checklist_meta (key, value) "
                "VALUES ('version', '1')")
            
            # Ensure checklist_versions exists for change history
            conn.execute(
                '''
                CREATE TABLE IF NOT EXISTS checklist_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    loan_type_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    published_by TEXT NOT NULL,
                    published_at TEXT NOT NULL
                )
                '''
            )
            
            # Seed-and-SYNC: on an empty table this seeds everything; on an
            # existing installation it inserts only the built-in items a code
            # upgrade introduced (matched by item_id), so new built-in checks
            # appear without wiping the database or the audit trail. Existing
            # rows are never modified here — edits stay with the edit API.
            existing = {r["item_id"] for r in conn.execute(
                "SELECT item_id FROM checklist_items").fetchall()}
            added = 0
            for pos, it in enumerate(CHECKLIST):
                if it.id in existing:
                    continue
                conn.execute(
                    """
                    INSERT INTO checklist_items
                      (item_id, section, text, mode, source_doc, recon_docs,
                       rule, condition_flag, inner_mode, inner_rule, criteria,
                       builtin, active, position, created_by, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?, 'seed', ?)
                    """,
                    (it.id, it.section, it.text, it.mode.value, it.source_doc,
                     json.dumps(list(it.recon_docs)), it.rule, it.condition,
                     it.inner_mode.value if it.inner_mode else None,
                     it.inner_rule, it.criteria, pos, _now()),
                )
                _audit(conn, it.id, "add", "seed", None,
                       {"item_id": it.id, "text": it.text, "mode": it.mode.value})
                added += 1
            if added and existing:
                _bump_version(conn)   # existing installs must re-evaluate
                
            if added:
                # Get the active checklist to snapshot
                rows = conn.execute("SELECT * FROM checklist_items WHERE active = 1 ORDER BY position, item_id").fetchall()
                snapshot_data = []
                for r in rows:
                    d = dict(r)
                    d["recon_docs"] = json.loads(d.get("recon_docs") or "[]")
                    d["builtin"] = bool(d["builtin"])
                    d["active"] = bool(d["active"])
                    snapshot_data.append(d)
                
                # Check if version 1 exists
                v_count = conn.execute("SELECT COUNT(*) as n FROM checklist_versions WHERE loan_type_id = 'housing' AND version = 1").fetchone()["n"]
                if v_count == 0:
                    conn.execute(
                        "INSERT INTO checklist_versions (loan_type_id, version, snapshot_json, published_by, published_at) VALUES (?, ?, ?, ?, ?)",
                        ("housing", 1, json.dumps(snapshot_data), "System (Seed)", _now())
                    )
                    
            conn.commit()
        finally:
            conn.close()


def _bump_version(conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE checklist_meta SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT) "
        "WHERE key = 'version'")


def version() -> int:
    conn = _connect()
    try:
        r = conn.execute(
            "SELECT value FROM checklist_meta WHERE key = 'version'").fetchone()
        return int(r["value"]) if r else 0
    finally:
        conn.close()


def _row_to_item(r: sqlite3.Row) -> ChecklistItem:
    return ChecklistItem(
        id=r["item_id"], section=r["section"], text=r["text"],
        mode=EvalMode(r["mode"]), source_doc=r["source_doc"],
        recon_docs=tuple(json.loads(r["recon_docs"] or "[]")),
        rule=r["rule"], condition=r["condition_flag"],
        inner_mode=EvalMode(r["inner_mode"]) if r["inner_mode"] else None,
        inner_rule=r["inner_rule"], criteria=r["criteria"],
    )


def load_active_checklist() -> list[ChecklistItem]:
    """The live checklist the evaluator runs, in stored order."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM checklist_items WHERE active = 1 "
            "ORDER BY position, item_id").fetchall()
        return [_row_to_item(r) for r in rows]
    finally:
        conn.close()


def list_items(include_inactive: bool = True) -> list[dict]:
    """Full rows for the checklist-manager UI (includes flags + provenance)."""
    conn = _connect()
    try:
        q = "SELECT * FROM checklist_items"
        if not include_inactive:
            q += " WHERE active = 1"
        q += " ORDER BY position, item_id"
        out = []
        for r in conn.execute(q).fetchall():
            d = dict(r)
            d["recon_docs"] = json.loads(d.get("recon_docs") or "[]")
            d["builtin"] = bool(d["builtin"])
            d["active"] = bool(d["active"])
            out.append(d)
        return out
    finally:
        conn.close()


def _get_row(conn: sqlite3.Connection, item_id: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM checklist_items WHERE item_id = ?",
                        (item_id,)).fetchone()


def _audit(conn: sqlite3.Connection, item_id: str, action: str, actor: str,
           before: Optional[dict], after: Optional[dict]) -> None:
    conn.execute(
        "INSERT INTO checklist_audit (item_id, action, actor, at, before_json, "
        "after_json) VALUES (?, ?, ?, ?, ?, ?)",
        (item_id, action, actor, _now(),
         json.dumps(before, ensure_ascii=False) if before else None,
         json.dumps(after, ensure_ascii=False) if after else None))


def _next_custom_id(conn: sqlite3.Connection) -> str:
    """Custom checkpoints get ids X1, X2, ... so they never collide with the
    built-in A1..R6 ids (which past decisions reference)."""
    rows = conn.execute(
        "SELECT item_id FROM checklist_items WHERE item_id LIKE 'X%'").fetchall()
    mx = 0
    for r in rows:
        try:
            mx = max(mx, int(r["item_id"][1:]))
        except ValueError:
            continue
    return f"X{mx + 1}"


def add_item(section: str, text: str, mode: str, docs: list[str],
             criteria: str, actor: str) -> dict:
    """Add a custom checkpoint. `docs` is which document types the AI should
    read for it (ignored for manual items). Returns the stored row."""
    section = (section or "").strip() or "X. Custom checks"
    text = (text or "").strip()
    if not text:
        raise ValueError("checkpoint text is required")
    if mode not in CUSTOM_MODES:
        raise ValueError(f"mode must be one of {CUSTOM_MODES}")
    docs = [d for d in (docs or []) if d in config.DOC_KEYS]
    if mode == EvalMode.AI_CHECK.value and not docs:
        raise ValueError("an AI-evaluated checkpoint needs at least one "
                         "document type to read")
    with _WRITE_LOCK:
        conn = _connect()
        try:
            item_id = _next_custom_id(conn)
            pos = conn.execute(
                "SELECT COALESCE(MAX(position), 0) + 1 AS p "
                "FROM checklist_items").fetchone()["p"]
            conn.execute(
                """
                INSERT INTO checklist_items
                  (item_id, section, text, mode, source_doc, recon_docs, rule,
                   criteria, builtin, active, position, created_by, created_at)
                VALUES (?, ?, ?, ?, NULL, ?, NULL, ?, 0, 1, ?, ?, ?)
                """,
                (item_id, section, text, mode, json.dumps(docs),
                 (criteria or "").strip() or None, pos, actor, _now()),
            )
            after = dict(_get_row(conn, item_id))
            _audit(conn, item_id, "add", actor, None, after)
            _bump_version(conn)
            conn.commit()
        finally:
            conn.close()
    return _public_row(after)


def edit_item(item_id: str, actor: str, *, text: Optional[str] = None,
              criteria: Optional[str] = None, section: Optional[str] = None,
              docs: Optional[list[str]] = None) -> dict:
    """Edit wording/criteria (any item) and section/docs (custom items only).
    A built-in item's mode and rule are code and cannot be edited here."""
    with _WRITE_LOCK:
        conn = _connect()
        try:
            row = _get_row(conn, item_id)
            if row is None:
                raise ValueError(f"unknown checklist item '{item_id}'")
            before = dict(row)
            sets: list[str] = []
            vals: list = []
            if text is not None and text.strip():
                sets.append("text = ?"); vals.append(text.strip())
            if criteria is not None:
                sets.append("criteria = ?"); vals.append(criteria.strip() or None)
            if section is not None and section.strip():
                sets.append("section = ?"); vals.append(section.strip())
            if docs is not None:
                if row["builtin"]:
                    raise ValueError("cannot change the documents of a built-in item")
                docs = [d for d in docs if d in config.DOC_KEYS]
                sets.append("recon_docs = ?"); vals.append(json.dumps(docs))
            if not sets:
                raise ValueError("nothing to change")
            sets.append("updated_by = ?"); vals.append(actor)
            sets.append("updated_at = ?"); vals.append(_now())
            vals.append(item_id)
            conn.execute(
                f"UPDATE checklist_items SET {', '.join(sets)} WHERE item_id = ?",
                vals)
            after = dict(_get_row(conn, item_id))
            _audit(conn, item_id, "edit", actor, before, after)
            _bump_version(conn)
            conn.commit()
        finally:
            conn.close()
    return _public_row(after)


def set_active(item_id: str, active: bool, actor: str) -> dict:
    """Deactivate ('remove') or reactivate a checkpoint. Nothing is deleted, so
    old decisions keep pointing at a real row and the change is reversible."""
    with _WRITE_LOCK:
        conn = _connect()
        try:
            row = _get_row(conn, item_id)
            if row is None:
                raise ValueError(f"unknown checklist item '{item_id}'")
            before = dict(row)
            conn.execute(
                "UPDATE checklist_items SET active = ?, updated_by = ?, "
                "updated_at = ? WHERE item_id = ?",
                (1 if active else 0, actor, _now(), item_id))
            after = dict(_get_row(conn, item_id))
            _audit(conn, item_id, "reactivate" if active else "deactivate",
                   actor, before, after)
            _bump_version(conn)
            conn.commit()
        finally:
            conn.close()
    return _public_row(after)


def _public_row(d: dict) -> dict:
    d = dict(d)
    d["recon_docs"] = json.loads(d.get("recon_docs") or "[]") \
        if isinstance(d.get("recon_docs"), str) else (d.get("recon_docs") or [])
    d["builtin"] = bool(d.get("builtin"))
    d["active"] = bool(d.get("active"))
    return d


def audit_log(limit: int = 200) -> list[dict]:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM checklist_audit ORDER BY id DESC LIMIT ?",
            (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
