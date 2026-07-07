"""
Break-glass account recovery — run from the server's terminal:

    python reset_admin.py <username>

Sets (or creates) the account with a password typed interactively (never on
the command line, so it stays out of shell history), makes it an active admin,
and writes a user_audit entry. Whoever has shell access to the server already
controls it, so this adds no new attack surface — it just turns "I locked
myself out" from a database surgery into one safe command.
"""
from __future__ import annotations

import getpass
import sqlite3
import sys
from datetime import datetime, timezone, timedelta

IST = timezone(timedelta(hours=5, minutes=30))

from hl_verifier import config, security
from hl_verifier.storage import users


def main() -> None:
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    username = sys.argv[1].strip().lower()
    if not username or not username.replace("_", "").replace(".", "").isalnum():
        print("username must be alphanumeric (dots/underscores allowed)")
        sys.exit(1)
    users.init_users()  # ensure tables exist
    pw = getpass.getpass(f"New password for '{username}' (min 8 chars): ")
    if len(pw) < 8:
        print("password must be at least 8 characters")
        sys.exit(1)
    if pw != getpass.getpass("Confirm password: "):
        print("passwords do not match")
        sys.exit(1)

    now = datetime.now(IST).isoformat()
    conn = sqlite3.connect(str(config.DB_PATH), timeout=30)
    try:
        existing = conn.execute("SELECT COUNT(*) FROM users WHERE username = ?",
                                (username,)).fetchone()[0]
        if existing:
            conn.execute(
                "UPDATE users SET password_hash = ?, role = 'admin', "
                "active = 1, password_changed_at = ? WHERE username = ?",
                (security.hash_password(pw), now, username))
            action = "reset (now admin, active)"
        else:
            conn.execute(
                "INSERT INTO users (username, password_hash, role, "
                "can_edit_checklist, active, created_at, created_by) "
                "VALUES (?, ?, 'admin', 1, 1, ?, 'cli')",
                (username, security.hash_password(pw), now))
            action = "created as admin"
        conn.execute(
            "INSERT INTO user_audit (actor, action, target, detail, at) "
            "VALUES ('cli', 'reset_admin', ?, ?, ?)",
            (username, action, now))
        conn.commit()
    finally:
        conn.close()
    print(f"[ok] '{username}' {action}. Sign in with the new password; "
          f"existing sessions for this user keep working until they expire.")


if __name__ == "__main__":
    main()
