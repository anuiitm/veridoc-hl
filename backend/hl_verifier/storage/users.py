"""
User store (SQLite, same database file as decisions).

Who can do what:
- role "admin": full control — manage users, grant/revoke the checklist-edit
  permission, and everything a checker can do.
- role "checker": review cases and record decisions. May also edit the
  checklist, but ONLY if an admin has granted `can_edit_checklist`.

Every administrative change (create user, grant/revoke, activate/deactivate,
password reset) is written to an append-only `user_audit` table so the trail of
"who gave whom which power" survives for compliance review.

Passwords are stored only as salted hashes (see security.py); this module never
sees or stores a plaintext password beyond hashing it at write time.
"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone, timedelta

IST = timezone(timedelta(hours=5, minutes=30))
from typing import Optional

from hl_verifier import config
from hl_verifier import security

_WRITE_LOCK = threading.Lock()

ROLES = ("admin", "checker", "super_admin", "maker", "approver", "applier")


def _now() -> str:
    return datetime.now(IST).isoformat()


def _connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(config.DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_users() -> None:
    """Create the tables. The first admin is normally created through the
    console's one-time setup screen (see /api/auth/setup); an account is
    bootstrapped here ONLY when HL_ADMIN_PASSWORD is explicitly set (scripted
    installs). No default password ever exists."""
    with _WRITE_LOCK:
        conn = _connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL,
                    can_edit_checklist INTEGER NOT NULL DEFAULT 0,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    created_by TEXT,
                    password_changed_at TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT NOT NULL,
                    detail TEXT,
                    at TEXT NOT NULL
                )
                """
            )
            n = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
            if n == 0 and config.ADMIN_BOOTSTRAP_PASSWORD:
                pw = config.ADMIN_BOOTSTRAP_PASSWORD
                conn.execute(
                    "INSERT INTO users (username, password_hash, role, "
                    "can_edit_checklist, active, created_at, created_by) "
                    "VALUES (?, ?, 'admin', 1, 1, ?, 'bootstrap')",
                    ("admin", security.hash_password(pw), _now()),
                )
                conn.execute(
                    "INSERT INTO user_audit (actor, action, target, detail, at) "
                    "VALUES ('bootstrap', 'create_user', 'admin', 'initial admin', ?)",
                    (_now(),),
                )
                print("[users] Bootstrapped first admin account 'admin' from "
                      "HL_ADMIN_PASSWORD. CHANGE IT after first login.")
            elif n == 0:
                print("[users] No accounts yet — the console will show the "
                      "one-time 'create first administrator' screen.")
            conn.commit()
        finally:
            conn.close()


def count_users() -> int:
    conn = _connect()
    try:
        return conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
    finally:
        conn.close()


def create_first_admin(username: str, password: str) -> dict:
    """One-time setup: create the FIRST account (an admin) when no accounts
    exist yet. Guarded by the same lock as every write so two simultaneous
    setup attempts cannot both succeed."""
    username = username.strip().lower()
    if not username or not username.replace("_", "").replace(".", "").isalnum():
        raise ValueError("username must be alphanumeric (dots/underscores allowed)")
    if len(password) < 8:
        raise ValueError("password must be at least 8 characters")
    with _WRITE_LOCK:
        conn = _connect()
        try:
            n = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
            if n > 0:
                raise PermissionError("setup already completed — accounts exist")
            conn.execute(
                "INSERT INTO users (username, password_hash, role, "
                "can_edit_checklist, active, created_at, created_by) "
                "VALUES (?, ?, 'admin', 1, 1, ?, 'setup')",
                (username, security.hash_password(password), _now()),
            )
            _audit(conn, "setup", "create_user", username,
                   "first administrator (one-time setup screen)")
            conn.commit()
        finally:
            conn.close()
    return get_user(username)


def _row_to_user(r: sqlite3.Row) -> dict:
    return {
        "id": r["id"],
        "username": r["username"],
        "role": r["role"],
        "can_edit_checklist": bool(r["can_edit_checklist"]) or r["role"] == "admin",
        "active": bool(r["active"]),
        "created_at": r["created_at"],
        "created_by": r["created_by"],
        "password_changed_at": r["password_changed_at"],
        "api_key": security.decrypt_api_key(r["api_key_enc"]) if "api_key_enc" in r.keys() and r["api_key_enc"] else None,
    }


def get_user(username: str) -> Optional[dict]:
    conn = _connect()
    try:
        r = conn.execute("SELECT * FROM users WHERE username = ?",
                         (username,)).fetchone()
        return _row_to_user(r) if r else None
    finally:
        conn.close()


def list_users() -> list[dict]:
    conn = _connect()
    try:
        rows = conn.execute("SELECT * FROM users ORDER BY username").fetchall()
        return [_row_to_user(r) for r in rows]
    finally:
        conn.close()


def verify_login(username: str, password: str) -> Optional[dict]:
    """Return the user dict if the credentials are valid AND the account is
    active; otherwise None. Constant behaviour on unknown users (we still hash)
    is not attempted here — SQLite lookup timing dominates anyway."""
    conn = _connect()
    try:
        r = conn.execute("SELECT * FROM users WHERE username = ?",
                         (username,)).fetchone()
    finally:
        conn.close()
    if r is None or not r["active"]:
        return None
    if not security.verify_password(password, r["password_hash"]):
        return None
    return _row_to_user(r)


def _audit(conn: sqlite3.Connection, actor: str, action: str, target: str,
           detail: str = "") -> None:
    conn.execute(
        "INSERT INTO user_audit (actor, action, target, detail, at) "
        "VALUES (?, ?, ?, ?, ?)", (actor, action, target, detail, _now()))


def create_user(username: str, password: str, role: str, actor: str) -> dict:
    username = username.strip().lower()
    if not username or not username.replace("_", "").replace(".", "").isalnum():
        raise ValueError("username must be alphanumeric (dots/underscores allowed)")
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    if len(password) < 8:
        raise ValueError("password must be at least 8 characters")
    with _WRITE_LOCK:
        conn = _connect()
        try:
            try:
                conn.execute(
                    "INSERT INTO users (username, password_hash, role, "
                    "can_edit_checklist, active, created_at, created_by) "
                    "VALUES (?, ?, ?, 0, 1, ?, ?)",
                    (username, security.hash_password(password), role,
                     _now(), actor),
                )
            except sqlite3.IntegrityError:
                raise ValueError(f"user '{username}' already exists")
            _audit(conn, actor, "create_user", username, f"role={role}")
            conn.commit()
        finally:
            conn.close()
    return get_user(username)


def set_role(username: str, role: str, actor: str) -> dict:
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    with _WRITE_LOCK:
        conn = _connect()
        try:
            cur = conn.execute(
                "UPDATE users SET role = ? WHERE username = ?",
                (role, username))
            if cur.rowcount == 0:
                raise ValueError(f"unknown user '{username}'")
            _audit(conn, actor, "set_role", username, f"role={role}")
            conn.commit()
        finally:
            conn.close()
    return get_user(username)

def set_checklist_permission(username: str, allowed: bool, actor: str) -> dict:
    """Admin grants or revokes the right to edit the checklist."""
    with _WRITE_LOCK:
        conn = _connect()
        try:
            cur = conn.execute(
                "UPDATE users SET can_edit_checklist = ? WHERE username = ?",
                (1 if allowed else 0, username))
            if cur.rowcount == 0:
                raise ValueError(f"unknown user '{username}'")
            _audit(conn, actor,
                   "grant_checklist_edit" if allowed else "revoke_checklist_edit",
                   username)
            conn.commit()
        finally:
            conn.close()
    return get_user(username)


def set_active(username: str, active: bool, actor: str) -> dict:
    with _WRITE_LOCK:
        conn = _connect()
        try:
            cur = conn.execute("UPDATE users SET active = ? WHERE username = ?",
                               (1 if active else 0, username))
            if cur.rowcount == 0:
                raise ValueError(f"unknown user '{username}'")
            _audit(conn, actor, "activate" if active else "deactivate", username)
            conn.commit()
        finally:
            conn.close()
    return get_user(username)


def set_api_key(username: str, api_key: str, actor: str) -> dict:
    """Set the user's Vertex/Gemini API key."""
    enc = security.encrypt_api_key(api_key) if api_key else None
    with _WRITE_LOCK:
        conn = _connect()
        try:
            cur = conn.execute("UPDATE users SET api_key_enc = ? WHERE username = ?",
                               (enc, username))
            if cur.rowcount == 0:
                raise ValueError(f"unknown user '{username}'")
            _audit(conn, actor, "set_api_key", username)
            conn.commit()
        finally:
            conn.close()
    return get_user(username)


def set_password(username: str, new_password: str, actor: str) -> None:
    if len(new_password) < 8:
        raise ValueError("password must be at least 8 characters")
    with _WRITE_LOCK:
        conn = _connect()
        try:
            cur = conn.execute(
                "UPDATE users SET password_hash = ?, password_changed_at = ? "
                "WHERE username = ?",
                (security.hash_password(new_password), _now(), username))
            if cur.rowcount == 0:
                raise ValueError(f"unknown user '{username}'")
            _audit(conn, actor, "set_password", username)
            conn.commit()
        finally:
            conn.close()


def audit_log(limit: int = 200) -> list[dict]:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM user_audit ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
