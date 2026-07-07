"""
Password hashing + session tokens + FastAPI auth dependencies.

Design (deliberately dependency-light, per the Workbench constraint):

- Password hashing prefers argon2 (argon2-cffi, installed on the Workbench
  image). If argon2 is not importable the code falls back to PBKDF2-HMAC-SHA256
  from the standard library, so the app still runs anywhere. Hashes are
  self-describing (argon2 hashes start with "$argon2", the fallback with
  "pbkdf2$"), so both kinds verify correctly side by side.

- Session tokens are compact HMAC-signed JSON (stdlib only):
      base64url(payload_json) + "." + base64url(HMAC_SHA256(secret, payload))
  The payload carries the username and an expiry. There is no server-side
  session table: verifying the signature + expiry, then re-reading the user row
  (so a deactivation or permission change applies IMMEDIATELY, not at token
  expiry) is the whole check.

- The signing secret comes from HL_AUTH_SECRET, else a generated secret is
  persisted next to the database so restarts do not log everyone out.

FastAPI dependencies exported:
    require_user             -> any active, authenticated user
    require_admin            -> role == admin
    require_checklist_editor -> admin, or checker with can_edit_checklist
"""
from __future__ import annotations

import base64
import hashlib
from cryptography.fernet import Fernet
import hmac
import json
import os
import secrets
import time
from typing import Optional

from fastapi import Depends, HTTPException, Request

from hl_verifier import config

# --- Password hashing ---------------------------------------------------------
try:
    from argon2 import PasswordHasher
    from argon2.exceptions import VerifyMismatchError

    _ph = PasswordHasher()
    ARGON2_AVAILABLE = True
except Exception:
    _ph = None
    ARGON2_AVAILABLE = False

_PBKDF2_ITERATIONS = 210_000


def hash_password(password: str) -> str:
    if ARGON2_AVAILABLE:
        return _ph.hash(password)
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                             bytes.fromhex(salt), _PBKDF2_ITERATIONS)
    return f"pbkdf2${_PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        if stored.startswith("$argon2"):
            if not ARGON2_AVAILABLE:
                return False
            try:
                return _ph.verify(stored, password)
            except VerifyMismatchError:
                return False
        if stored.startswith("pbkdf2$"):
            _, iters, salt, want = stored.split("$", 3)
            dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                     bytes.fromhex(salt), int(iters))
            return hmac.compare_digest(dk.hex(), want)
    except Exception:
        return False
    return False


# --- Signing secret ------------------------------------------------------------
def _get_secret() -> bytes:
    # 1. Environment variable
    hl_auth_secret = os.environ.get("HL_AUTH_SECRET")
    if hl_auth_secret:
        return hl_auth_secret.encode("utf-8")

    # 2. Persisted secret on disk
    path = config.DB_PATH.parent / ".auth_secret"
    if path.exists():
        return path.read_bytes()

    # 3. Generate and persist new secret
    sec = os.urandom(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(sec)
    os.chmod(path, 0o600)
    print("[security] Generated a new signing secret and wrote it to", path)
    return sec


_signing_secret: Optional[bytes] = None


def get_secret() -> bytes:
    global _signing_secret
    if _signing_secret is None:
        _signing_secret = _get_secret()
    return _signing_secret

def _get_encryption_key() -> bytes:
    """Derive a Fernet key from the signing secret for encrypting API keys."""
    sec = get_secret()
    # Fernet requires a URL-safe base64-encoded 32-byte key.
    # We hash our auth secret to 32 bytes and b64 encode it.
    digest = hashlib.sha256(sec).digest()
    return base64.urlsafe_b64encode(digest)

def encrypt_api_key(key: str) -> str:
    """Encrypt a plaintext API key."""
    if not key: return ""
    f = Fernet(_get_encryption_key())
    return f.encrypt(key.encode("utf-8")).decode("utf-8")

def decrypt_api_key(enc: str) -> str:
    """Decrypt a ciphertext API key."""
    if not enc: return ""
    try:
        f = Fernet(_get_encryption_key())
        return f.decrypt(enc.encode("utf-8")).decode("utf-8")
    except Exception:
        return ""


# --- Tokens ---------------------------------------------------------------------
def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def issue_token(username: str) -> str:
    payload = json.dumps({
        "u": username,
        "iat": int(time.time()),
        "exp": int(time.time()) + config.TOKEN_TTL_HOURS * 3600,
    }, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(get_secret(), payload, hashlib.sha256).digest()
    return _b64e(payload) + "." + _b64e(sig)


def read_token(token: str) -> Optional[str]:
    """Return the username if the token is genuine and unexpired, else None."""
    try:
        p64, s64 = token.split(".", 1)
        payload = _b64d(p64)
        want = hmac.new(get_secret(), payload, hashlib.sha256).digest()
        if not hmac.compare_digest(want, _b64d(s64)):
            return None
        obj = json.loads(payload)
        if int(obj.get("exp", 0)) < time.time():
            return None
        return str(obj.get("u", "")) or None
    except Exception:
        return None


# --- Login brute-force throttle -----------------------------------------------
# In-memory, per-username: 5 wrong passwords within 15 minutes locks the
# account out of LOGIN for 5 minutes (existing sessions are unaffected). This
# is deliberately simple — the goal is to make password guessing impractical
# on an internal tool, not to be a full WAF.
_LOCK_THRESHOLD = int(os.environ.get("HL_LOGIN_LOCK_THRESHOLD", "5"))
_LOCK_WINDOW_S = int(os.environ.get("HL_LOGIN_LOCK_WINDOW_S", "900"))
_LOCK_DURATION_S = int(os.environ.get("HL_LOGIN_LOCK_DURATION_S", "300"))
_failed_logins: dict[str, list[float]] = {}


def login_locked_for(username: str) -> int:
    """Seconds until this username may try again (0 = not locked)."""
    now = time.time()
    fails = [t for t in _failed_logins.get(username, ())
             if now - t < _LOCK_WINDOW_S]
    _failed_logins[username] = fails
    if len(fails) < _LOCK_THRESHOLD:
        return 0
    remaining = int(fails[-1] + _LOCK_DURATION_S - now)
    return max(remaining, 0)


def record_login_failure(username: str) -> None:
    _failed_logins.setdefault(username, []).append(time.time())


def clear_login_failures(username: str) -> None:
    _failed_logins.pop(username, None)


# --- FastAPI dependencies ---------------------------------------------------------
# The session cookie is a FIRST-CLASS credential, not just an iframe fallback:
# the Vertex AI Workbench inverting proxy STRIPS the Authorization header from
# forwarded requests (it uses that header for its own identity system), so a
# bearer-token-only design logs in fine and then 401s on every next call.
# Cookies pass through the proxy. CSRF containment for cookie auth:
#   - the cookie is SameSite=Lax (browsers do not send it on cross-site POSTs)
#   - state-changing methods must ALSO carry a custom header (CSRF_HEADER);
#     a cross-site page can attach one only via a CORS preflight, which this
#     API never grants.
SESSION_COOKIE = "hl_session"
CSRF_HEADER = "X-Requested-With"
_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def _bearer(request: Request) -> Optional[str]:
    h = request.headers.get("Authorization", "")
    if h.lower().startswith("bearer "):
        return h[7:].strip()
    return None


# Synthetic identity used when auth is switched off (HL_AUTH_MODE=off).
_AUTH_OFF_USER = {"username": "admin", "role": "admin",
                  "can_edit_checklist": True, "active": True,
                  "created_at": None, "created_by": "auth-off",
                  "password_changed_at": None}


def require_user(request: Request) -> dict:
    """Authenticate the request. Credentials are tried in order:

    1. Authorization: Bearer — but ONLY if it validates. The Workbench
       inverting proxy does not merely strip this header, it can REPLACE it
       with Google's own token; a header that fails validation therefore
       falls through to the cookie instead of failing the request.
    2. The HttpOnly session cookie (set at login). For state-changing methods
       cookie auth additionally requires the CSRF_HEADER (see note above).

    Re-reads the user row on every call, so a deactivated account or a
    revoked permission takes effect immediately."""
    from hl_verifier.storage import users  # local import: avoid import cycle

    if config.AUTH_MODE == "off":
        return dict(_AUTH_OFF_USER)

    saw_credential = False
    username = None
    token = _bearer(request)
    if token:
        saw_credential = True
        username = read_token(token)
    via_cookie = False
    if username is None:
        ck = request.cookies.get(SESSION_COOKIE)
        if ck:
            saw_credential = True
            cku = read_token(ck)
            if cku:
                username = cku
                via_cookie = True
    if username is None:
        raise HTTPException(
            status_code=401,
            detail="session expired — sign in again" if saw_credential
                   else "not signed in")
    if via_cookie and request.method.upper() not in _SAFE_METHODS \
            and not request.headers.get(CSRF_HEADER):
        raise HTTPException(
            status_code=401,
            detail=f"missing {CSRF_HEADER} header (CSRF guard for cookie auth)")
    user = users.get_user(username)
    if user is None or not user["active"]:
        raise HTTPException(status_code=401, detail="account unavailable")
    return user


def require_admin(user: dict = Depends(require_user)) -> dict:
    if user["role"] not in ("admin", "super_admin", "maker", "approver", "applier"):
        raise HTTPException(status_code=403, detail="admin access required")
    return user


def require_super_admin(user: dict = Depends(require_user)) -> dict:
    if user["role"] not in ("super_admin", "admin"):
        raise HTTPException(status_code=403, detail="super admin access required")
    return user


def require_maker(user: dict = Depends(require_user)) -> dict:
    if user["role"] not in ("maker", "super_admin", "admin"):
        raise HTTPException(status_code=403, detail="maker access required")
    return user


def require_approver(user: dict = Depends(require_user)) -> dict:
    if user["role"] not in ("approver", "super_admin", "admin"):
        raise HTTPException(status_code=403, detail="approver access required")
    return user


def require_applier(user: dict = Depends(require_user)) -> dict:
    if user["role"] not in ("applier", "super_admin", "admin"):
        raise HTTPException(status_code=403, detail="applier access required")
    return user


def require_checklist_editor(user: dict = Depends(require_user)) -> dict:
    if user["role"] in ("admin", "super_admin", "maker") or user.get("can_edit_checklist"):
        return user
    raise HTTPException(
        status_code=403,
        detail="you do not have permission to edit the checklist — "
               "ask an admin to grant it")

