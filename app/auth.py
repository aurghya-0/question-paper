"""Accounts: mobile number + password, admin-created.

- Passwords are hashed with scrypt (standard library) and a random salt per user.
- A session is an HMAC-signed cookie carrying the user id, the user's session_version and an expiry. Resetting a
  password or deactivating an account bumps session_version, which ends every session of that user at once.
- New accounts get a temporary password and must set their own at first login (must_change_password).
- AUTH_REQUIRED=false turns sign-in off for local development; then every request acts as no one (None).
"""

import base64
import hashlib
import hmac
import json
import re
import secrets
import time

from fastapi import Depends, HTTPException, Request

from app import db
from app.config import Settings, get_settings

COOKIE = "qp_session"
MIN_PASSWORD_LENGTH = 8
_fallback_secret = secrets.token_bytes(32)  # used only if SECRET_KEY is unset: sessions end on restart

# ---------- mobile numbers ----------

_MOBILE = re.compile(r"^[6-9]\d{9}$")


def normalize_mobile(raw: str) -> str | None:
    """'+91 98300 12345', '098300-12345', '9830012345' -> '9830012345'; None if not an Indian mobile number."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if _MOBILE.match(digits) else None


# ---------- passwords ----------

_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return "scrypt${n}${r}${p}${salt}${digest}".format(
        **_SCRYPT, salt=base64.b64encode(salt).decode(), digest=base64.b64encode(digest).decode()
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), dklen=len(expected),
                                n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


_DUMMY_HASH = hash_password(secrets.token_urlsafe(12))


def burn_time_verifying(password: str) -> None:
    """Spend the same time as a real check, so response time doesn't reveal whether a mobile number exists."""
    verify_password(password, _DUMMY_HASH)


def password_problem(password: str) -> str | None:
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"পাসওয়ার্ড অন্তত {MIN_PASSWORD_LENGTH} অক্ষরের হতে হবে।"
    if len(password) > 200:
        return "পাসওয়ার্ড খুব লম্বা।"
    if password.isdigit() and len(set(password)) <= 2:
        return "এত সহজ পাসওয়ার্ড চলবে না।"
    return None


_TEMP_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i: easy to read out over the phone


def temporary_password() -> str:
    """e.g. 'k7p2-x9qm-4hdw': 12 random characters, ~59 bits, easy to dictate."""
    raw = "".join(secrets.choice(_TEMP_ALPHABET) for _ in range(12))
    return "-".join(raw[i:i + 4] for i in range(0, 12, 4))


# ---------- session tokens ----------

def _secret(s: Settings) -> bytes:
    return s.secret_key.encode() if s.secret_key else _fallback_secret


def _sign(payload: bytes, s: Settings) -> str:
    return hmac.new(_secret(s), payload, hashlib.sha256).hexdigest()


def make_token(user: db.User, s: Settings) -> str:
    payload = json.dumps(
        {"u": user.id, "v": user.session_version, "e": int(time.time() + s.session_days * 86400)}
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=") + "." + _sign(payload, s)


def read_token(token: str | None, s: Settings) -> db.User | None:
    """The signed-in user for a cookie value, or None if missing, forged, expired, revoked or deactivated."""
    if not token or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    try:
        payload = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        data = json.loads(payload)
    except (ValueError, TypeError):
        return None
    if not hmac.compare_digest(_sign(payload, s), sig):
        return None
    if not isinstance(data, dict) or data.get("e", 0) < time.time() or not isinstance(data.get("u"), int):
        return None
    user = db.get_user(data["u"])
    if user is None or not user.active or user.session_version != data.get("v"):
        return None
    return user


def set_session_cookie(response, request: Request, user: db.User) -> None:
    s = get_settings()
    response.set_cookie(
        COOKIE, make_token(user, s), max_age=s.session_days * 86400,
        httponly=True, samesite="lax", secure=request.url.scheme == "https", path="/",
    )


# ---------- FastAPI dependencies ----------

def optional_user(request: Request) -> db.User | None:
    s = get_settings()
    if not s.auth_required:
        return None
    return read_token(request.cookies.get(COOKIE), s)


def signed_in_user(request: Request) -> db.User | None:
    """Signed in (a temporary password is fine): None when sign-in is off, 401 when not signed in."""
    if not get_settings().auth_required:
        return None
    user = optional_user(request)
    if user is None:
        raise HTTPException(401, "আগে মোবাইল নম্বর আর পাসওয়ার্ড দিয়ে প্রবেশ করুন।")
    return user


def current_user(user: db.User | None = Depends(signed_in_user)) -> db.User | None:
    """Signed in with their own password (not a temporary one)."""
    if user is not None and user.must_change_password:
        raise HTTPException(403, "আগে নিজের নতুন পাসওয়ার্ড ঠিক করুন।")
    return user


def admin_user(user: db.User | None = Depends(current_user)) -> db.User:
    if not get_settings().auth_required:
        raise HTTPException(404)  # no accounts to manage when sign-in is off
    if user is None or not user.is_admin:
        raise HTTPException(403, "এই পাতাটি শুধু প্রশাসকের জন্য।")
    return user
