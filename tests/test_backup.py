"""Database backups to R2 and restore (app/backup.py, app.manage)."""

import gzip
import sqlite3

import pytest

from app import auth, backup, db, manage
from app.config import get_settings
from tests.test_storage import FakeStorage


@pytest.fixture
def fake(monkeypatch):
    store = FakeStorage()
    monkeypatch.setattr(manage, "get_storage", lambda: store)
    return store


def add_user(mobile="9830000021", name="রীনা"):
    return db.create_user(mobile, name, auth.hash_password("password-123"), "teacher", must_change_password=False)


def test_snapshot_uploads_a_valid_gzipped_database(fake, tmp_path):
    add_user()
    key = backup.snapshot(fake)
    assert key.startswith("backups/app-") and key.endswith(".db.gz")
    assert fake.objects[key]["type"] == "application/gzip"
    copy = tmp_path / "copy.db"
    copy.write_bytes(gzip.decompress(fake.objects[key]["body"]))
    rows = sqlite3.connect(copy).execute("SELECT mobile FROM users").fetchall()
    assert rows == [("9830000021",)]


def test_old_backups_are_pruned(fake):
    for i in range(5):
        fake.objects[f"backups/app-2026010{i}-000000.db.gz"] = {"body": b"", "type": "", "filename": None}
    fake.objects["papers/1/x/paper.pdf"] = {"body": b"", "type": "", "filename": None}   # not a backup: untouched
    key = backup.snapshot(fake, keep=3)
    assert backup.backup_keys(fake) == ["backups/app-20260103-000000.db.gz", "backups/app-20260104-000000.db.gz", key]
    assert "papers/1/x/paper.pdf" in fake.objects


def test_restore_brings_accounts_back(fake):
    user = add_user()
    backup.snapshot(fake)
    path = get_settings().database_path
    path.unlink()
    db.init_db()
    assert not db.has_any_user()
    backup.restore(fake)
    restored = db.get_user_by_mobile("9830000021")
    assert restored.id == user.id and auth.verify_password("password-123", restored.password_hash)


def test_restore_refuses_a_corrupt_backup(fake):
    add_user()
    fake.objects["backups/app-20990101-000000.db.gz"] = {"body": gzip.compress(b"not a database" * 100),
                                                         "type": "", "filename": None}
    with pytest.raises(Exception):
        backup.restore(fake)
    assert db.get_user_by_mobile("9830000021") is not None   # the existing database was left alone


def test_restore_without_backups(fake):
    with pytest.raises(FileNotFoundError):
        backup.restore(fake)


def test_manage_restore_guards_existing_accounts(fake, capsys):
    add_user()
    backup.snapshot(fake)
    with pytest.raises(SystemExit, match="already has accounts"):
        manage.main(["restore-backup"])
    manage.main(["restore-backup", "--force"])
    assert "Restored backups/app-" in capsys.readouterr().out


def test_manage_has_database_and_list(fake, capsys):
    with pytest.raises(SystemExit) as code:
        manage.main(["has-database"])
    assert code.value.code == 1
    add_user()
    with pytest.raises(SystemExit) as code:
        manage.main(["has-database"])
    assert code.value.code == 0
    manage.main(["backup-now"])
    manage.main(["list-backups"])
    assert capsys.readouterr().out.count("backups/app-") == 2


def test_cli_account_change_backs_up(fake, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "cli-admin-pass")
    manage.main(["create-admin", "--mobile", "9830000022", "--name", "Admin"])
    assert len(backup.backup_keys(fake)) == 1


def test_changes_mark_the_database_dirty(monkeypatch):
    monkeypatch.setattr(backup, "_dirty", False)
    backup.mark_dirty()
    assert backup._dirty is True
