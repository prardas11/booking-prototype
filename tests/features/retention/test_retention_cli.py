import sys
from datetime import date

from features.retention import retention_service
from repositories.booking_repository import BookingRepository
from repositories.database import Database


def _database_with_an_old_booking(tmp_path, app_db, users):
    BookingRepository(app_db).insert_booking(
        user_id=users["student"].user_id,
        resource_id=1,
        booking_date="2025-09-10",
        start_time="10:00",
        end_time="11:00",
        reason="Study",
        booking_code="100001",
    )
    app_db.commit()
    db_path = tmp_path / "cli.db"
    import sqlite3

    with sqlite3.connect(db_path) as disk:
        app_db.backup(disk)
    return db_path


def test_main_issues_notices_then_deletes_after_the_reply_window(
    tmp_path, app_db, users, monkeypatch, capsys
):
    db_path = _database_with_an_old_booking(tmp_path, app_db, users)

    monkeypatch.setattr(sys, "argv", ["prog", "--db", str(db_path), "--today", "2026-12-01"])
    retention_service.main()
    assert "Notices issued: 1." in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["prog", "--db", str(db_path), "--today", "2026-12-31"])
    retention_service.main()
    out = capsys.readouterr().out
    assert "Deleted 1 booking(s) (1 notice(s))" in out
    assert "Audit rows purged: 0." in out

    connection = Database(db_path).connect()
    try:
        assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 0
    finally:
        connection.close()


def test_main_defaults_to_today_when_no_date_is_given(tmp_path, app_db, users, monkeypatch, capsys):
    db_path = _database_with_an_old_booking(tmp_path, app_db, users)
    monkeypatch.setattr(sys, "argv", ["prog", "--db", str(db_path)])
    retention_service.main()
    # Anything dated 2025-09-10 is past 12 months from any real "today" after 2026-09-10.
    assert date.today() > date(2026, 9, 10)
    assert "Notices issued: 1." in capsys.readouterr().out


def test_main_migrates_an_older_database_before_running(tmp_path, monkeypatch, capsys):
    import sqlite3

    db_path = tmp_path / "old.db"
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    Database(db_path).initialize(connection)
    for statement in (
        "DROP TRIGGER bookings_delete_requires_cancelled",
        "DROP TABLE retention_override",
        "DROP TABLE retention_notice",
        "ALTER TABLE users DROP COLUMN is_masked",
        "PRAGMA user_version = 8",
    ):
        connection.execute(statement)
    connection.commit()
    connection.close()

    monkeypatch.setattr(sys, "argv", ["prog", "--db", str(db_path), "--today", "2026-12-01"])
    retention_service.main()
    assert "Notices issued: 0." in capsys.readouterr().out

    connection = sqlite3.connect(db_path)
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 9
    connection.close()
