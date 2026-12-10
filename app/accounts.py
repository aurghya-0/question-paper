"""Sign-in, password change and the admin's account management (API routes)."""

import logging
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app import auth, backup, db
from app.config import get_settings
from app.ratelimit import AttemptLimiter

log = logging.getLogger(__name__)
router = APIRouter()

_limiters: dict[str, AttemptLimiter] = {}


def login_limiter() -> AttemptLimiter:
    """Failed sign-ins, counted per IP and per mobile number (slows down password guessing)."""
    if "login" not in _limiters:
        _limiters["login"] = AttemptLimiter(get_settings().login_attempts_per_15_min, 15 * 60)
    return _limiters["login"]


def reset_limiters() -> None:
    _limiters.clear()


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# ---------- session ----------

class SignIn(BaseModel):
    mobile: str = Field(max_length=30)
    password: str = Field(max_length=200)


@router.get("/api/session")
def session(user: db.User | None = Depends(auth.optional_user)):
    if not get_settings().auth_required:
        return {"auth_required": False, "signed_in": True, "user": None}
    return {"auth_required": True, "signed_in": user is not None, "user": user.public() if user else None}


@router.post("/api/session")
def sign_in(body: SignIn, request: Request, response: Response):
    if not get_settings().auth_required:
        return {"signed_in": True, "user": None}
    mobile = auth.normalize_mobile(body.mobile)
    limiter = login_limiter()
    keys = [f"ip:{_client_ip(request)}"] + ([f"mobile:{mobile}"] if mobile else [])
    wait = max(limiter.blocked(k) for k in keys)
    if wait:
        raise HTTPException(429, "অনেকবার ভুল পাসওয়ার্ড দেওয়া হয়েছে। ১৫ মিনিট পরে আবার চেষ্টা করুন।",
                            headers={"Retry-After": str(wait)})

    user = db.get_user_by_mobile(mobile) if mobile else None
    ok = user is not None and auth.verify_password(body.password, user.password_hash)
    if user is None:
        auth.burn_time_verifying(body.password)
    if not ok or not user.active:
        for k in keys:
            limiter.failed(k)
        log.info("failed sign-in for %s from %s", mobile or "invalid number", _client_ip(request))
        # Same message for unknown number, wrong password and turned-off account: don't reveal which numbers exist.
        raise HTTPException(401, "মোবাইল নম্বর বা পাসওয়ার্ড ঠিক নয়। ভুলে গেলে বিদ্যালয়ের প্রশাসককে বলুন।")

    for k in keys:
        limiter.succeeded(k)
    db.update_user(user.id, last_login=time.time())
    auth.set_session_cookie(response, request, user)
    log.info("sign-in: user %s", user.id)
    return {"signed_in": True, "user": user.public()}


@router.delete("/api/session")
def sign_out(response: Response):
    response.delete_cookie(auth.COOKIE, path="/")
    return {"signed_in": False}


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


@router.post("/api/account/password")
def change_password(body: PasswordChange, request: Request, response: Response,
                    user: db.User | None = Depends(auth.signed_in_user)):
    """Teachers set their own password (required after a temporary one). Signs out their other devices."""
    if user is None:
        raise HTTPException(404)
    if not auth.verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "বর্তমান পাসওয়ার্ডটি ঠিক নয়।")
    problem = auth.password_problem(body.new_password)
    if problem:
        raise HTTPException(400, problem)
    if body.new_password == body.current_password:
        raise HTTPException(400, "নতুন পাসওয়ার্ড আগেরটির থেকে আলাদা হতে হবে।")
    db.update_user(user.id, password_hash=auth.hash_password(body.new_password), must_change_password=False)
    db.bump_session_version(user.id)
    fresh = db.get_user(user.id)
    auth.set_session_cookie(response, request, fresh)   # keep this device signed in
    log.info("password changed: user %s", user.id)
    backup.mark_dirty()
    return {"user": fresh.public()}


# ---------- admin: accounts ----------

class NewUser(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    mobile: str = Field(max_length=30)
    role: Literal["teacher", "admin"] = "teacher"


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    role: Literal["teacher", "admin"] | None = None
    active: bool | None = None


def _get_or_404(user_id: int) -> db.User:
    user = db.get_user(user_id)
    if user is None:
        raise HTTPException(404, "অ্যাকাউন্টটি পাওয়া যায়নি।")
    return user


@router.get("/api/admin/users")
def list_users(admin: db.User = Depends(auth.admin_user)):
    s = get_settings()
    users = db.list_users_with_usage()
    for u in users:
        u["cost_inr"] = round(u["cost_usd"] * s.usd_to_inr, 2)
        u["cost_inr_30d"] = round(u["cost_usd_30d"] * s.usd_to_inr, 2)
    return {"users": users, "me": admin.id}


@router.post("/api/admin/users", status_code=201)
def create_user(body: NewUser, admin: db.User = Depends(auth.admin_user)):
    mobile = auth.normalize_mobile(body.mobile)
    if mobile is None:
        raise HTTPException(400, "সঠিক ১০ অঙ্কের মোবাইল নম্বর লিখুন।")
    if db.get_user_by_mobile(mobile):
        raise HTTPException(409, "এই মোবাইল নম্বরে আগেই একটি অ্যাকাউন্ট আছে।")
    temp = auth.temporary_password()
    user = db.create_user(mobile, body.name.strip(), auth.hash_password(temp), body.role, must_change_password=True)
    log.info("admin %s created user %s (%s)", admin.id, user.id, body.role)
    backup.mark_dirty()
    return {"user": user.public(), "temporary_password": temp}


@router.patch("/api/admin/users/{user_id}")
def update_user(user_id: int, body: UserUpdate, admin: db.User = Depends(auth.admin_user)):
    user = _get_or_404(user_id)
    fields = body.model_dump(exclude_none=True)
    if not fields:
        return {"user": user.public()}
    losing_admin = (fields.get("role") == "teacher" or fields.get("active") is False) and user.is_admin
    if losing_admin and db.count_active_admins(exclude_id=user.id) == 0:
        raise HTTPException(409, "অন্তত একজন সক্রিয় প্রশাসক থাকতেই হবে।")
    if "name" in fields:
        fields["name"] = fields["name"].strip()
    db.update_user(user.id, **fields)
    if fields.get("active") is False or "role" in fields:
        db.bump_session_version(user.id)   # sign them out so the change takes effect at once
    log.info("admin %s updated user %s: %s", admin.id, user.id, sorted(fields))
    backup.mark_dirty()
    return {"user": db.get_user(user.id).public()}


@router.post("/api/admin/users/{user_id}/reset-password")
def reset_password(user_id: int, admin: db.User = Depends(auth.admin_user)):
    user = _get_or_404(user_id)
    temp = auth.temporary_password()
    db.update_user(user.id, password_hash=auth.hash_password(temp), must_change_password=True)
    db.bump_session_version(user.id)
    log.info("admin %s reset the password of user %s", admin.id, user.id)
    backup.mark_dirty()
    return {"user": db.get_user(user.id).public(), "temporary_password": temp}
