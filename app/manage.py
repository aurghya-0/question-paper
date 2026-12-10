"""Account administration from the server's command line.

    python -m app.manage create-admin --mobile 9830012345 --name "Head Master"
    python -m app.manage reset-password --mobile 9830012345      # prints a temporary password
    python -m app.manage list-users
    python -m app.manage has-admin                               # exit code 0 if an active admin exists
    python -m app.manage list-backups | backup-now               # database backups in R2
    python -m app.manage restore-backup [--key K] [--force]      # newest backup unless --key; see app/backup.py
    python -m app.manage has-database                            # exit code 0 if the database has accounts
    python -m app.manage bank-backfill                           # file papers already in R2 into the question bank

create-admin reads the password from ADMIN_PASSWORD, or asks for it (twice) on a terminal, or reads one line from
stdin. In Docker:  docker exec -it question-paper python -m app.manage create-admin --mobile ... --name ...
"""

import argparse
import getpass
import os
import sys

import json

from app import auth, backup, bank, db, storage as storage_mod
from app.storage import get_storage


def _read_password() -> str:
    if os.environ.get("ADMIN_PASSWORD"):
        return os.environ["ADMIN_PASSWORD"]
    if sys.stdin.isatty():
        first = getpass.getpass("Password (8+ characters): ")
        if first != getpass.getpass("Repeat password: "):
            sys.exit("Passwords do not match.")
        return first
    return sys.stdin.readline().rstrip("\n")


def create_admin(args) -> None:
    mobile = auth.normalize_mobile(args.mobile)
    if mobile is None:
        sys.exit("Not a valid 10-digit Indian mobile number.")
    existing = db.get_user_by_mobile(mobile)
    password = _read_password()
    problem = auth.password_problem(password)
    if problem:
        sys.exit(f"Password not accepted: at least {auth.MIN_PASSWORD_LENGTH} characters, not trivial.")
    if existing:
        # Re-running create-admin for an existing number makes it an active admin with the new password.
        db.update_user(existing.id, role="admin", active=True, password_hash=auth.hash_password(password),
                       must_change_password=False, name=args.name or existing.name)
        db.bump_session_version(existing.id)
        print(f"Updated {mobile}: active admin with the new password.")
        _backup_after_change()
        return
    db.create_user(mobile, args.name or "Admin", auth.hash_password(password), "admin", must_change_password=False)
    print(f"Created admin {mobile}.")
    _backup_after_change()


def reset_password(args) -> None:
    mobile = auth.normalize_mobile(args.mobile)
    user = db.get_user_by_mobile(mobile) if mobile else None
    if user is None:
        sys.exit("No account with that mobile number.")
    temp = auth.temporary_password()
    db.update_user(user.id, password_hash=auth.hash_password(temp), must_change_password=True, active=True)
    db.bump_session_version(user.id)
    print(f"Temporary password for {user.name} ({mobile}): {temp}")
    print("They must choose their own password when they sign in.")
    _backup_after_change()


def list_users(_args) -> None:
    for u in db.list_users_with_usage():
        state = "active" if u["active"] else "off"
        print(f"{u['mobile']}  {u['role']:<7}  {state:<6}  papers={u['papers']:<4}  ${u['cost_usd']:.2f}  {u['name']}")


def has_admin(_args) -> None:
    sys.exit(0 if db.count_active_admins() > 0 else 1)


def has_database(_args) -> None:
    sys.exit(0 if db.has_any_user() else 1)


def _storage_or_exit():
    storage = get_storage()
    if storage is None:
        sys.exit("R2 is not configured (R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET).")
    return storage


def _backup_after_change() -> None:
    """Account changes made here aren't seen by the running app's backup loop, so back up directly."""
    storage = get_storage()
    if storage is None:
        return
    try:
        print("Backed up to R2:", backup.snapshot(storage))
    except Exception as e:  # the change itself succeeded; say so but don't fail
        print(f"Warning: backup to R2 failed ({e}); the app will back up after its next change.")


def list_backups(_args) -> None:
    keys = backup.backup_keys(_storage_or_exit())
    print("\n".join(keys) if keys else "No backups yet.")


def backup_now(_args) -> None:
    print("Backed up to R2:", backup.snapshot(_storage_or_exit()))


def restore_backup(args) -> None:
    storage = _storage_or_exit()
    if db.has_any_user() and not args.force:
        sys.exit("This database already has accounts. Restoring would replace them; add --force to do it anyway.")
    key = backup.restore(storage, args.key)
    db.init_db()   # adds any columns newer than the backup
    print(f"Restored {key}. Accounts: {len(db.list_users_with_usage())}.")


def bank_backfill(_args) -> None:
    """File questions from papers stored in R2 before the bank existed (they have no chapter/difficulty tags)."""
    storage = _storage_or_exit()
    with db.connect() as c:
        rows = c.execute("SELECT job_id, user_id, subject FROM papers "
                         "WHERE status = 'done' AND stored = 1 AND deleted = 0").fetchall()
    papers = added = 0
    for r in rows:
        try:
            paper = json.loads(storage.read(storage_mod.object_key(r["user_id"], r["job_id"], "paper.json")))
        except Exception as e:
            print(f"skipped {r['job_id']}: {e}")
            continue
        papers += 1
        added += bank.add_paper(r["job_id"], r["user_id"], r["subject"], paper)
    print(f"Read {papers} stored papers; {added} new questions added to the bank.")
    if added:
        _backup_after_change()


def main(argv: list[str] | None = None) -> None:
    db.init_db()
    ap = argparse.ArgumentParser(prog="python -m app.manage", description="Manage question-paper accounts")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("create-admin", help="create an admin (or make an existing account admin)")
    c.add_argument("--mobile", required=True)
    c.add_argument("--name")
    c.set_defaults(func=create_admin)
    r = sub.add_parser("reset-password", help="give an account a new temporary password")
    r.add_argument("--mobile", required=True)
    r.set_defaults(func=reset_password)
    sub.add_parser("list-users", help="list accounts with paper counts").set_defaults(func=list_users)
    sub.add_parser("has-admin", help="exit 0 if an active admin exists").set_defaults(func=has_admin)
    sub.add_parser("has-database", help="exit 0 if the database has any accounts").set_defaults(func=has_database)
    sub.add_parser("list-backups", help="list database backups in R2").set_defaults(func=list_backups)
    sub.add_parser("backup-now", help="back up the database to R2 now").set_defaults(func=backup_now)
    rb = sub.add_parser("restore-backup", help="restore the database from R2 (newest backup by default)")
    rb.add_argument("--key", help="a specific backup, as shown by list-backups")
    rb.add_argument("--force", action="store_true", help="replace a database that already has accounts")
    rb.set_defaults(func=restore_backup)
    sub.add_parser("bank-backfill", help="add questions from papers already stored in R2 to the question bank"
                   ).set_defaults(func=bank_backfill)
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
