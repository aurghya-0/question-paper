"""SQLite storage for accounts and the paper log. Standard library only; one short-lived connection per call.

Tables:
  users   one row per teacher/admin (mobile number is the login id)
  papers  one row per generated (or failed) paper, for the admin's usage view
"""

import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

from app.config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id                    INTEGER PRIMARY KEY,
    mobile                TEXT NOT NULL UNIQUE,
    name                  TEXT NOT NULL,
    password_hash         TEXT NOT NULL,
    role                  TEXT NOT NULL CHECK (role IN ('admin', 'teacher')),
    active                INTEGER NOT NULL DEFAULT 1,
    must_change_password  INTEGER NOT NULL DEFAULT 1,
    session_version       INTEGER NOT NULL DEFAULT 0,
    created_at            REAL NOT NULL,
    last_login            REAL
);
CREATE TABLE IF NOT EXISTS papers (
    id           INTEGER PRIMARY KEY,
    job_id       TEXT NOT NULL UNIQUE,
    user_id      INTEGER REFERENCES users(id),
    created_at   REAL NOT NULL,
    class_level  INTEGER NOT NULL,
    subject      TEXT NOT NULL,
    full_marks   INTEGER NOT NULL,
    semester     INTEGER,
    status       TEXT NOT NULL,
    cost_usd     REAL
);
CREATE INDEX IF NOT EXISTS papers_user ON papers(user_id, created_at);
CREATE TABLE IF NOT EXISTS bank_questions (
    id           INTEGER PRIMARY KEY,
    fingerprint  TEXT NOT NULL UNIQUE,            -- same question twice is stored once
    job_id       TEXT,                            -- source paper (never shown to teachers)
    user_id      INTEGER,                         -- who generated it (never shown to teachers)
    created_at   REAL NOT NULL,
    class_level  INTEGER NOT NULL,
    subject      TEXT NOT NULL,                   -- subject key from boards.py
    semester     INTEGER,
    language     TEXT NOT NULL,
    chapter      TEXT NOT NULL DEFAULT '',
    difficulty   TEXT NOT NULL DEFAULT 'medium',
    type         TEXT NOT NULL,
    marks        INTEGER NOT NULL,
    text         TEXT NOT NULL,
    math         TEXT,
    options      TEXT,                            -- JSON list for MCQs
    answer       TEXT,
    deleted      INTEGER NOT NULL DEFAULT 0       -- removed by an admin
);
CREATE INDEX IF NOT EXISTS bank_filter ON bank_questions(class_level, subject, deleted, chapter, type);
"""

# Columns added after the first release; init_db() adds any that an existing database lacks.
# Columns added to bank_questions after it was first created (in-place migration in init_db).
BANK_COLUMNS = {
    "diagram": "TEXT",   # figure spec (app/diagrams.py), drawn again wherever the question is shown
    "parts": "TEXT",     # JSON list of {text, marks, answer} for a split question
}

PAPER_COLUMNS = {
    "topic": "TEXT",
    "scope": "TEXT",
    "language": "TEXT",
    "duration_minutes": "INTEGER",
    "question_count": "INTEGER",
    "has_key": "INTEGER NOT NULL DEFAULT 0",
    "stored": "INTEGER NOT NULL DEFAULT 0",     # files uploaded to R2
    "deleted": "INTEGER NOT NULL DEFAULT 0",    # removed by the teacher (row kept for the admin's cost totals)
}


@dataclass
class User:
    id: int
    mobile: str
    name: str
    password_hash: str
    role: str
    active: bool
    must_change_password: bool
    session_version: int
    created_at: float
    last_login: float | None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "mobile": self.mobile, "role": self.role,
                "must_change_password": self.must_change_password}


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = get_settings().database_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as c:
        c.execute("PRAGMA journal_mode = WAL")
        c.executescript(SCHEMA)
        have = {row["name"] for row in c.execute("PRAGMA table_info(papers)")}
        for name, decl in PAPER_COLUMNS.items():
            if name not in have:
                c.execute(f"ALTER TABLE papers ADD COLUMN {name} {decl}")
        have = {row["name"] for row in c.execute("PRAGMA table_info(bank_questions)")}
        for name, decl in BANK_COLUMNS.items():
            if name not in have:
                c.execute(f"ALTER TABLE bank_questions ADD COLUMN {name} {decl}")


def _user(row: sqlite3.Row | None) -> User | None:
    if row is None:
        return None
    return User(**{**dict(row), "active": bool(row["active"]),
                   "must_change_password": bool(row["must_change_password"])})


# ---------- users ----------

def get_user(user_id: int) -> User | None:
    with connect() as c:
        return _user(c.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def get_user_by_mobile(mobile: str) -> User | None:
    with connect() as c:
        return _user(c.execute("SELECT * FROM users WHERE mobile = ?", (mobile,)).fetchone())


def create_user(mobile: str, name: str, password_hash: str, role: str, must_change_password: bool = True) -> User:
    with connect() as c:
        cur = c.execute(
            "INSERT INTO users (mobile, name, password_hash, role, must_change_password, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (mobile, name, password_hash, role, int(must_change_password), time.time()),
        )
        user_id = cur.lastrowid
    return get_user(user_id)  # type: ignore[arg-type,return-value]


def update_user(user_id: int, **fields) -> None:
    allowed = {"name", "role", "active", "password_hash", "must_change_password", "last_login"}
    if not fields or not set(fields) <= allowed:
        raise ValueError(f"cannot update {set(fields) - allowed}")
    sets = ", ".join(f"{k} = ?" for k in fields)
    values = [int(v) if isinstance(v, bool) else v for v in fields.values()]
    with connect() as c:
        c.execute(f"UPDATE users SET {sets} WHERE id = ?", (*values, user_id))


def bump_session_version(user_id: int) -> None:
    """Invalidate every existing session of this user (password reset, deactivation, sign out everywhere)."""
    with connect() as c:
        c.execute("UPDATE users SET session_version = session_version + 1 WHERE id = ?", (user_id,))


def count_active_admins(exclude_id: int | None = None) -> int:
    with connect() as c:
        row = c.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1 AND id != ?", (exclude_id or -1,)
        ).fetchone()
    return row[0]


def has_any_user() -> bool:
    with connect() as c:
        return c.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None


def list_users_with_usage() -> list[dict]:
    """All accounts with their paper counts and API cost (all time and last 30 days)."""
    month_ago = time.time() - 30 * 86400
    with connect() as c:
        rows = c.execute(
            """
            SELECT u.id, u.name, u.mobile, u.role, u.active, u.must_change_password, u.created_at, u.last_login,
                   COUNT(p.id) FILTER (WHERE p.status = 'done')                          AS papers,
                   COALESCE(SUM(p.cost_usd), 0)                                          AS cost_usd,
                   COUNT(p.id) FILTER (WHERE p.status = 'done' AND p.created_at >= ?)    AS papers_30d,
                   COALESCE(SUM(p.cost_usd) FILTER (WHERE p.created_at >= ?), 0)         AS cost_usd_30d,
                   MAX(p.created_at)                                                     AS last_paper
            FROM users u LEFT JOIN papers p ON p.user_id = u.id
            GROUP BY u.id
            ORDER BY u.active DESC, u.name COLLATE NOCASE
            """,
            (month_ago, month_ago),
        ).fetchall()
    return [
        {**dict(r), "active": bool(r["active"]), "must_change_password": bool(r["must_change_password"]),
         "cost_usd": round(r["cost_usd"], 4), "cost_usd_30d": round(r["cost_usd_30d"], 4)}
        for r in rows
    ]


# ---------- paper log ----------

def log_paper(job_id: str, user_id: int | None, class_level: int, subject: str, full_marks: int,
              semester: int | None, status: str, cost_usd: float | None, **extra) -> None:
    """Record a finished (or failed) paper. extra: any of PAPER_COLUMNS (topic, question_count, stored, ...)."""
    unknown = set(extra) - set(PAPER_COLUMNS)
    if unknown:
        raise ValueError(f"unknown paper fields {unknown}")
    cols = ["job_id", "user_id", "created_at", "class_level", "subject", "full_marks", "semester", "status",
            "cost_usd", *extra]
    values = [job_id, user_id, time.time(), class_level, subject, full_marks, semester, status, cost_usd,
              *(int(v) if isinstance(v, bool) else v for v in extra.values())]
    with connect() as c:
        c.execute(
            f"INSERT OR REPLACE INTO papers ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", values
        )


def get_paper(job_id: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT * FROM papers WHERE job_id = ? AND deleted = 0", (job_id,)).fetchone()
    return dict(row) if row else None


def list_papers(user_id: int | None, limit: int = 30, offset: int = 0) -> tuple[list[dict], int]:
    """A user's finished papers, newest first, and how many there are in total."""
    where = "status = 'done' AND deleted = 0 AND " + ("user_id = ?" if user_id is not None else "user_id IS NULL")
    args = (user_id,) if user_id is not None else ()
    with connect() as c:
        total = c.execute(f"SELECT COUNT(*) FROM papers WHERE {where}", args).fetchone()[0]
        rows = c.execute(
            f"SELECT * FROM papers WHERE {where} ORDER BY created_at DESC LIMIT ? OFFSET ?", (*args, limit, offset)
        ).fetchall()
    return [dict(r) for r in rows], total


def mark_paper_deleted(job_id: str) -> None:
    with connect() as c:
        c.execute("UPDATE papers SET deleted = 1, stored = 0 WHERE job_id = ?", (job_id,))
