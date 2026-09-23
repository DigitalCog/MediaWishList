"""
Tests for app/restore.py - the TODO 46 CLI that replaces docs/Backups.md's
former "stop the container, manually copy a .bak file, restart" procedure.
Mirrors tests/test_scheduler.py's fake-backup-dir setup for _backup_database.
"""
from pathlib import Path

import pytest

from app import database, restore


def _setup_fake_db(tmp_path, monkeypatch, db_content: bytes = b"live-db-bytes"):
    monkeypatch.setattr(database, "DATA_DIR", tmp_path)
    monkeypatch.setattr(database, "DB_FILENAME", "movies.db")
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    monkeypatch.setattr(database, "BACKUP_DIR", backup_dir)
    (tmp_path / "movies.db").write_bytes(db_content)
    return backup_dir


def _make_backup(backup_dir: Path, name: str, content: bytes = b"backup-bytes") -> Path:
    path = backup_dir / name
    path.write_bytes(content)
    return path


def test_list_backups_returns_empty_list_when_none_exist(tmp_path, monkeypatch):
    _setup_fake_db(tmp_path, monkeypatch)
    assert restore.list_backups() == []


def test_list_backups_returns_backups_newest_first(tmp_path, monkeypatch):
    backup_dir = _setup_fake_db(tmp_path, monkeypatch)
    older = _make_backup(backup_dir, "movies.db.20260101T000000.bak")
    newer = _make_backup(backup_dir, "movies.db.20260102T000000.bak")

    assert restore.list_backups() == [newer, older]


def test_restore_backup_copies_backup_over_live_db_file(tmp_path, monkeypatch):
    backup_dir = _setup_fake_db(tmp_path, monkeypatch, db_content=b"stale-live-bytes")
    backup = _make_backup(backup_dir, "movies.db.20260101T000000.bak", content=b"backup-bytes")

    db_path = restore.restore_backup(backup)

    assert db_path == tmp_path / "movies.db"
    assert db_path.read_bytes() == b"backup-bytes"


def test_restore_backup_raises_for_a_missing_backup_file(tmp_path, monkeypatch):
    _setup_fake_db(tmp_path, monkeypatch)
    with pytest.raises(FileNotFoundError):
        restore.restore_backup(tmp_path / "backups" / "does-not-exist.bak")


def test_main_lists_backups_when_no_argument_given(tmp_path, monkeypatch, capsys):
    backup_dir = _setup_fake_db(tmp_path, monkeypatch)
    _make_backup(backup_dir, "movies.db.20260101T000000.bak")

    exit_code = restore.main([])

    assert exit_code == 0
    assert "movies.db.20260101T000000.bak" in capsys.readouterr().out


def test_main_reports_no_backups_found(tmp_path, monkeypatch, capsys):
    _setup_fake_db(tmp_path, monkeypatch)

    exit_code = restore.main([])

    assert exit_code == 0
    assert "No backups found" in capsys.readouterr().out


def test_main_restores_with_yes_flag_skipping_prompt(tmp_path, monkeypatch, capsys):
    backup_dir = _setup_fake_db(tmp_path, monkeypatch, db_content=b"stale-live-bytes")
    _make_backup(backup_dir, "movies.db.20260101T000000.bak", content=b"backup-bytes")

    def fail_if_prompted(prompt=""):
        raise AssertionError("should not prompt when --yes is given")

    monkeypatch.setattr("builtins.input", fail_if_prompted)

    exit_code = restore.main(["movies.db.20260101T000000.bak", "--yes"])

    assert exit_code == 0
    assert (tmp_path / "movies.db").read_bytes() == b"backup-bytes"
    assert "Restored" in capsys.readouterr().out


def test_main_resolves_a_bare_filename_against_backup_dir(tmp_path, monkeypatch):
    backup_dir = _setup_fake_db(tmp_path, monkeypatch, db_content=b"stale-live-bytes")
    _make_backup(backup_dir, "movies.db.20260101T000000.bak", content=b"backup-bytes")

    exit_code = restore.main(["movies.db.20260101T000000.bak", "--yes"])

    assert exit_code == 0
    assert (tmp_path / "movies.db").read_bytes() == b"backup-bytes"


def test_main_aborts_when_confirmation_is_declined(tmp_path, monkeypatch, capsys):
    backup_dir = _setup_fake_db(tmp_path, monkeypatch, db_content=b"stale-live-bytes")
    _make_backup(backup_dir, "movies.db.20260101T000000.bak", content=b"backup-bytes")
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")

    exit_code = restore.main(["movies.db.20260101T000000.bak"])

    assert exit_code == 1
    assert (tmp_path / "movies.db").read_bytes() == b"stale-live-bytes"
    assert "Aborted" in capsys.readouterr().out


def test_main_restores_when_confirmation_is_accepted(tmp_path, monkeypatch):
    backup_dir = _setup_fake_db(tmp_path, monkeypatch, db_content=b"stale-live-bytes")
    _make_backup(backup_dir, "movies.db.20260101T000000.bak", content=b"backup-bytes")
    monkeypatch.setattr("builtins.input", lambda prompt="": "y")

    exit_code = restore.main(["movies.db.20260101T000000.bak"])

    assert exit_code == 0
    assert (tmp_path / "movies.db").read_bytes() == b"backup-bytes"


def test_main_reports_an_error_for_a_nonexistent_backup(tmp_path, monkeypatch, capsys):
    _setup_fake_db(tmp_path, monkeypatch)

    exit_code = restore.main(["does-not-exist.bak", "--yes"])

    assert exit_code == 1
    assert "No such backup" in capsys.readouterr().out
