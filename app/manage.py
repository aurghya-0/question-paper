"""Account administration from the server's command line.

    python -m app.manage create-admin --mobile 9830012345 --name "Head Master"
    python -m app.manage reset-password --mobile 9830012345      # prints a temporary password
    python -m app.manage list-users
    python -m app.manage has-admin                               # exit code 0 if an active admin exists

create-admin reads the password from ADMIN_PASSWORD, or asks for it (twice) on a terminal, or reads one line from
stdin. In Docker:  docker exec -it question-paper python -m app.manage create-admin --mobile ... --name ...
"""

import argparse
import getpass
import os
import sys

from app import auth, db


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
        return
    db.create_user(mobile, args.name or "Admin", auth.hash_password(password), "admin", must_change_password=False)
    print(f"Created admin {mobile}.")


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


def list_users(_args) -> None:
    for u in db.list_users_with_usage():
        state = "active" if u["active"] else "off"
        print(f"{u['mobile']}  {u['role']:<7}  {state:<6}  papers={u['papers']:<4}  ${u['cost_usd']:.2f}  {u['name']}")


def has_admin(_args) -> None:
    sys.exit(0 if db.count_active_admins() > 0 else 1)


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
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
