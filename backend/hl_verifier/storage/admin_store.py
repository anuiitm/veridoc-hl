import sqlite3
import threading
from typing import Optional, List, Dict, Any
import json

from hl_verifier import config

_WRITE_LOCK = threading.Lock()

def _connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(config.DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn

def init_admin_db() -> None:
    with _WRITE_LOCK:
        conn = _connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS loan_types (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    icon TEXT,
                    description TEXT,
                    status TEXT NOT NULL,
                    draft_status TEXT DEFAULT 'draft',
                    scheduled_time TEXT,
                    points_count INTEGER DEFAULT 0,
                    last_updated TEXT NOT NULL
                )
                """
            )
            # Seed the housing loan type if it doesn't exist
            n = conn.execute("SELECT COUNT(*) AS n FROM loan_types").fetchone()["n"]
            if n == 0:
                conn.execute(
                    """
                    INSERT INTO loan_types (id, name, icon, description, status, draft_status, scheduled_time, points_count, last_updated)
                    VALUES ('housing', 'Housing Loan', 'home', 'Standard home loan verification', 'active', 'draft', NULL, 0, datetime('now', '+05:30'))
                    """
                )
            
            # Migration: add columns if they don't exist
            try:
                conn.execute("ALTER TABLE loan_types ADD COLUMN draft_status TEXT DEFAULT 'draft'")
                conn.execute("ALTER TABLE loan_types ADD COLUMN scheduled_time TEXT")
            except sqlite3.OperationalError:
                pass # Columns already exist
                
            try:
                conn.execute("ALTER TABLE admin_checklist_items ADD COLUMN source_doc TEXT")
                conn.execute("ALTER TABLE admin_checklist_items ADD COLUMN recon_docs TEXT")
                conn.execute("ALTER TABLE admin_checklist_items ADD COLUMN rule TEXT")
                conn.execute("ALTER TABLE admin_checklist_items ADD COLUMN condition_flag TEXT")
                conn.execute("ALTER TABLE admin_checklist_items ADD COLUMN inner_mode TEXT")
                conn.execute("ALTER TABLE admin_checklist_items ADD COLUMN inner_rule TEXT")
            except sqlite3.OperationalError:
                pass # Columns already exist
            
            conn.execute(
                """
                    CREATE TABLE IF NOT EXISTS admin_checklist_items (
                        id TEXT PRIMARY KEY,
                        loan_type_id TEXT NOT NULL,
                        section TEXT NOT NULL,
                        text TEXT NOT NULL,
                        mode TEXT NOT NULL,
                        source_doc TEXT,
                        recon_docs TEXT,
                        rule TEXT,
                        condition_flag TEXT,
                        inner_mode TEXT,
                        inner_rule TEXT,
                        criteria TEXT,
                        active INTEGER DEFAULT 1,
                        position INTEGER DEFAULT 0,
                        FOREIGN KEY(loan_type_id) REFERENCES loan_types(id)
                    )
                """
            )
            
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS checklist_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    loan_type_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    published_by TEXT NOT NULL,
                    published_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_category TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    details TEXT,
                    user TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()
        finally:
            conn.close()

def log_audit(event_category: str, target_id: str, action: str, details: dict, user: str) -> None:
    with _WRITE_LOCK:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO audit_logs (event_category, target_id, action, details, user, created_at)
                VALUES (?, ?, ?, ?, ?, datetime('now', '+05:30'))
                """,
                (event_category, target_id, action, json.dumps(details) if details else None, user)
            )
            conn.commit()
        finally:
            conn.close()

def get_audit_logs(category: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _connect()
    try:
        if category:
            rows = conn.execute("SELECT * FROM audit_logs WHERE event_category = ? ORDER BY id DESC", (category,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

def get_loan_types() -> List[Dict[str, Any]]:
    conn = _connect()
    try:
        rows = conn.execute("SELECT * FROM loan_types ORDER BY name").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

def get_loan_type(loan_type_id: str) -> Optional[Dict[str, Any]]:
    conn = _connect()
    try:
        r = conn.execute("SELECT * FROM loan_types WHERE id = ?", (loan_type_id,)).fetchone()
        return dict(r) if r else None
    finally:
        conn.close()

def get_admin_checklist(loan_type_id: str) -> List[Dict[str, Any]]:
    conn = _connect()
    try:
        rows = conn.execute("SELECT * FROM admin_checklist_items WHERE loan_type_id = ? ORDER BY position", (loan_type_id,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

def save_admin_checklist(loan_type_id: str, items: List[Dict[str, Any]], user: str = "system") -> None:
    with _WRITE_LOCK:
        conn = _connect()
        try:
            # 1. Get current items to calculate diff
            current_rows = conn.execute("SELECT * FROM admin_checklist_items WHERE loan_type_id = ?", (loan_type_id,)).fetchall()
            current_items = {r['id']: dict(r) for r in current_rows}
            new_items_dict = {item.get('id'): item for item in items if item.get('id') and not item.get('id').startswith('new_')}
            
            # Simple replace-all strategy for draft changes
            conn.execute("DELETE FROM admin_checklist_items WHERE loan_type_id = ?", (loan_type_id,))
            for idx, item in enumerate(items):
                item_id = item.get('id', f"new_{idx}")
                conn.execute(
                    """
                    INSERT INTO admin_checklist_items 
                    (id, loan_type_id, section, text, mode, source_doc, recon_docs, rule, condition_flag, inner_mode, inner_rule, criteria, active, position)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (item_id, loan_type_id, item.get('section', ''), 
                     item.get('text', ''), item.get('mode', 'manual'),
                     item.get('source_doc'),
                     item.get('recon_docs'),
                     item.get('rule'),
                     item.get('condition'),
                     item.get('inner_mode'),
                     item.get('inner_rule'),
                     item.get('criteria', ''),
                     1 if item.get('active', True) else 0, idx)
                )
                
                if item_id.startswith('new_') or item_id not in current_items:
                    # Log addition
                    conn.execute(
                        "INSERT INTO audit_logs (event_category, target_id, action, details, user, created_at) VALUES (?, ?, ?, ?, ?, datetime('now', '+05:30'))",
                        ("checklist", loan_type_id, "point_added", json.dumps({"text": item.get('text')}), user)
                    )
                else:
                    # Check modifications
                    old = current_items[item_id]
                    if old['text'] != item.get('text') or old['criteria'] != item.get('criteria'):
                        conn.execute(
                            "INSERT INTO audit_logs (event_category, target_id, action, details, user, created_at) VALUES (?, ?, ?, ?, ?, datetime('now', '+05:30'))",
                            ("checklist", loan_type_id, "point_modified", json.dumps({"old_text": old['text'], "new_text": item.get('text')}), user)
                        )
            
            # Log deletions
            for old_id, old_item in current_items.items():
                if old_id not in new_items_dict:
                    conn.execute(
                        "INSERT INTO audit_logs (event_category, target_id, action, details, user, created_at) VALUES (?, ?, ?, ?, ?, datetime('now', '+05:30'))",
                        ("checklist", loan_type_id, "point_deleted", json.dumps({"text": old_item['text']}), user)
                    )
            
            # Update points_count in loan_types
            conn.execute(
                "UPDATE loan_types SET points_count = ?, last_updated = datetime('now', '+05:30') WHERE id = ?",
                (len(items), loan_type_id)
            )
            conn.commit()
        finally:
            conn.close()

def update_draft_status(loan_type_id: str, status: str, scheduled_time: Optional[str] = None) -> None:
    conn = _connect()
    try:
        if scheduled_time is not None:
            conn.execute("UPDATE loan_types SET draft_status = ?, scheduled_time = ? WHERE id = ?", (status, scheduled_time, loan_type_id))
        else:
            conn.execute("UPDATE loan_types SET draft_status = ? WHERE id = ?", (status, loan_type_id))
        conn.commit()
    finally:
        conn.close()

def publish_checklist(loan_type_id: str, published_by: str) -> None:
    # 1. Fetch current draft from admin_checklist_items
    items = get_admin_checklist(loan_type_id)
    
    with _WRITE_LOCK:
        conn = _connect()
        try:
            # 2. Get next version number
            r = conn.execute("SELECT MAX(version) as max_v FROM checklist_versions WHERE loan_type_id = ?", (loan_type_id,)).fetchone()
            next_v = (r["max_v"] or 0) + 1
            
            # 3. Save snapshot
            conn.execute(
                """
                INSERT INTO checklist_versions (loan_type_id, version, snapshot_json, published_by, published_at)
                VALUES (?, ?, ?, ?, datetime('now', '+05:30'))
                """,
                (loan_type_id, next_v, json.dumps(items), published_by)
            )
            
            # 4. Sync to user backend's checklist_items table 
            # Note: The user backend evaluates off checklist_items table. 
            # We will merge/replace items for this loan type.
            # In VeriDoc v2, the user backend uses `checklist_items` table.
            conn.execute("DELETE FROM checklist_items")
            for idx, item in enumerate(items):
                item_id = item.get('id', f"X{idx+1}")
                if item_id.startswith("new_"):
                    item_id = f"X{idx+1}"
                conn.execute(
                    """
                    INSERT INTO checklist_items 
                    (item_id, section, text, mode, source_doc, recon_docs, rule,
                     condition_flag, inner_mode, inner_rule, criteria, builtin, active,
                     position, created_by, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', '+05:30'))
                    """,
                    (item_id, item.get('section', ''), item.get('text', ''),
                     item.get('mode', 'ai_check'), 
                     item.get('source_doc'), 
                     item.get('recon_docs') if item.get('recon_docs') is not None else '[]',
                     item.get('rule'), 
                     item.get('condition'), 
                     item.get('inner_mode'), 
                     item.get('inner_rule'), 
                     item.get('criteria', ''), 0,
                     1 if item.get('active', True) else 0, idx, published_by)
                )
            
            # We also need to bump the checklist_meta version to trigger re-evaluation
            conn.execute("UPDATE checklist_meta SET value = value + 1 WHERE key = 'version'")
            if conn.execute("SELECT changes()").fetchone()[0] == 0:
                conn.execute("INSERT INTO checklist_meta (key, value) VALUES ('version', '1')")
                
            # Reset draft status after publishing
            conn.execute("UPDATE loan_types SET draft_status = 'draft', scheduled_time = NULL WHERE id = ?", (loan_type_id,))
            
            conn.commit()
            
            # 5. Log
            conn.execute(
                "INSERT INTO audit_logs (event_category, target_id, action, details, user, created_at) VALUES (?, ?, ?, ?, ?, datetime('now', '+05:30'))",
                ("checklist", loan_type_id, "published", json.dumps({"version": next_v, "items_count": len(items)}), published_by)
            )
            conn.commit()
        finally:
            conn.close()

def get_checklist_versions(loan_type_id: str) -> List[Dict[str, Any]]:
    conn = _connect()
    try:
        rows = conn.execute("SELECT * FROM checklist_versions WHERE loan_type_id = ? ORDER BY version DESC", (loan_type_id,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
