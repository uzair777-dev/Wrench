"""Regression tests for audit F-17: a corrupt-database reset must be reported, not silent."""

from pathlib import Path

from wrench.storage import db


def test_corrupt_database_reset_is_reported_once(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(db, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(db, "_corruption_notice", None)
    (tmp_path / "wrench.db").write_bytes(b"this is definitely not a sqlite database" * 200)

    conn = db.get_connection()
    conn.close()

    notice = db.take_corruption_notice()
    assert notice is not None
    assert notice.name.startswith("wrench.corrupt-")
    assert notice.exists()
    assert db.take_corruption_notice() is None  # consumed


def test_healthy_database_reports_nothing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(db, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(db, "_corruption_notice", None)

    conn = db.get_connection()
    conn.close()

    assert db.take_corruption_notice() is None
