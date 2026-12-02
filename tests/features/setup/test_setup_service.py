import sqlite3

import pytest

from features.setup.setup_service import SetupService
from repositories.seeder import Seeder
from repositories.user_repository import UserRepository


def test_ensure_database_seeds_and_loads_the_directory(tmp_path):
    db_path = tmp_path / "bookings.db"
    dataset = tmp_path / "people.csv"
    Seeder.generate_warwick_people_csv(dataset, count=30)

    SetupService(db_path).ensure_database(dataset)

    with sqlite3.connect(db_path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 8
        assert connection.execute("SELECT COUNT(*) FROM warwick_people").fetchone()[0] > 0


def test_missing_custom_directory_file_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        SetupService(tmp_path / "bookings.db").ensure_database(tmp_path / "missing.csv")


def test_connect_enforces_foreign_keys(tmp_path):
    db_path = tmp_path / "bookings.db"
    sqlite3.connect(db_path).close()
    connection = SetupService(db_path).connect()
    try:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        connection.close()


def test_every_start_tops_up_upcoming_sessions_without_duplicates(tmp_path):
    """The app always has sessions to book, whatever today's date is (T2-02)."""
    from datetime import date

    db_path = tmp_path / "bookings.db"
    dataset = tmp_path / "people.csv"
    Seeder.generate_warwick_people_csv(dataset, count=30)
    today = date.today().isoformat()

    def upcoming():
        with sqlite3.connect(db_path) as connection:
            return connection.execute(
                "SELECT COUNT(*) FROM session_slot WHERE session_date >= ?", (today,)
            ).fetchone()[0]

    SetupService(db_path).ensure_database(dataset)
    first = upcoming()
    SetupService(db_path).ensure_database(dataset)

    assert first > 0
    assert upcoming() == first


def test_every_start_keeps_one_mock_disrupted_booking_for_the_demo(tmp_path):
    """A demo student always has an advance booking on a closed day (T2-05)."""
    from features.suggestions.disruption_service import DisruptionService
    from repositories.database import Database

    db_path = tmp_path / "bookings.db"
    dataset = tmp_path / "people.csv"
    Seeder.generate_warwick_people_csv(dataset, count=30)

    SetupService(db_path).ensure_database(dataset)
    SetupService(db_path).ensure_database(dataset)

    connection = Database(db_path).connect()
    try:
        student = UserRepository(connection).fetch_user_by_institutional_id("STU000001")
        [alert] = DisruptionService(connection).my_alerts(student)
        assert alert.reason == "closed_date"
        assert alert.suggestions  # there is somewhere else to go
    finally:
        connection.close()
