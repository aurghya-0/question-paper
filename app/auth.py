"""Access-code sign-in.

Teachers' codes are configured on the server:  ACCESS_CODES="রীনা দাস=k7p2x9;Headmaster=m4q8z1"
(one code can also be shared by a whole staff room). A correct code gives a signed session cookie that lasts
SESSION_DAYS. Removing a code from ACCESS_CODES ends that teacher's sessions at once.
With ACCESS_CODES empty, sign-in is off (local development).
"""

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time

from fastapi import HTTPException, Request

from app.config import Settings, get_settings

log = logging.getLogger(__name__)

COOKIE = "qp_session"
MIN_CODE_LENGTH = 6
_fallback_secret = secrets.token_bytes(32)  # used only if SECRET_KEY is unset: sessions end on restart


def parse_codes(raw: str) -> dict[str, str]:
    """'Name=code;Name2=code2' -> {code: name}. Short codes are rejected so they can't be guessed easily."""
    codes: dict[str, str] = {}
    for part in raw.split(";"):
        if not part.strip():
            continue
        name, sep, code = part.rpartition("=")
        name, code = name.strip(), code.strip()
        if not sep or not name or len(code) < MIN_CODE_LENGTH:
            raise ValueError(f"ACCESS_CODES entry must be 'name=code' with a code of {MIN_CODE_LENGTH}+ characters")
        codes[code] = name
    return codes


def _secret(s: Settings) -> bytes:
    return s.secret_key.encode() if s.secret_key else _fallback_secret


def _sign(payload: bytes, s: Settings) -> str:
    return hmac.new(_secret(s), payload, hashlib.sha256).hexdigest()


def auth_enabled(s: Settings | None = None) -> bool:
    return bool((s or get_settings()).access_codes.strip())


def check_code(code: str, s: Settings) -> str | None:
    """Teacher name for a correct code, else None. Compares every code in constant time."""
    match = None
    for known, name in parse_codes(s.access_codes).items():
        if hmac.compare_digest(known.encode(), code.strip().encode()):
            match = name
    return match


def make_token(name: str, s: Settings) -> str:
    payload = json.dumps({"n": name, "e": int(time.time() + s.session_days * 86400)}, ensure_ascii=False).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=") + "." + _sign(payload, s)


def read_token(token: str | None, s: Settings) -> str | None:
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
    if not isinstance(data, dict) or data.get("e", 0) < time.time():
        return None
    name = data.get("n")
    # A teacher whose code was removed from ACCESS_CODES is signed out.
    return name if name in parse_codes(s.access_codes).values() else None


def current_teacher(request: Request) -> str | None:
    """FastAPI dependency: the signed-in teacher's name, None when sign-in is off, 401 otherwise."""
    s = get_settings()
    if not auth_enabled(s):
        return None
    name = read_token(request.cookies.get(COOKIE), s)
    if name is None:
        raise HTTPException(401, "প্রবেশ কোড দিয়ে আগে প্রবেশ করুন।")
    return name
