import sqlite3

import pytest

from features.setup.setup_service import SetupService
from repositories.seeder import Seeder


def test_ensure_database_seeds_and_loads_the_directory(tmp_path):
    db_path = tmp_path / "bookings.db"
    dataset = tmp_path / "people.csv"
    Seeder.generate_warwick_people_csv(dataset, count=30)

    SetupService(db_path).ensure_database(dataset)

    with sqlite3.connect(db_path) as connection:

        assert connection.execute("PRAGMA user_version").fetchone()[0] == 9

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


# ------------------------------------------------- st.connection start-up path

def _session_on(path):
    """A SQLAlchemy session, as ``st.connection("app_db", type="sql").session`` gives."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    return Session(create_engine(f"sqlite:///{path}"))


def _counts(path):
    with sqlite3.connect(path) as connection:
        return {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("resources", "users", "bookings", "warwick_people", "session_slot")
        }


@pytest.fixture
def people_csv(tmp_path):
    return Seeder.generate_warwick_people_csv(tmp_path / "people.csv", count=60)


def test_init_db_builds_and_seeds_an_empty_database(tmp_path, people_csv):
    db_path = tmp_path / "app.db"
    _init(db_path, people_csv)

    counts = _counts(db_path)
    assert all(count > 0 for count in counts.values()), counts
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 9
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        triggers = connection.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type = 'trigger'"
        ).fetchone()[0]
    assert triggers > 0


def _init(db_path, people_csv):
    session = _session_on(db_path)
    try:
        SetupService.init_db(SetupService.wrap_session(session), people_csv)
    finally:
        session.close()


def test_init_db_is_idempotent(tmp_path, people_csv):
    db_path = tmp_path / "app.db"
    _init(db_path, people_csv)
    first = _counts(db_path)

    _init(db_path, people_csv)

    assert _counts(db_path) == first


def test_purge_empties_every_table_then_init_db_reseeds(tmp_path, people_csv):
    db_path = tmp_path / "app.db"
    session = _session_on(db_path)
    try:
        connection = SetupService.wrap_session(session)
        SetupService.init_db(connection, people_csv)
        seeded = _counts(db_path)

        deleted = SetupService.purge(connection)

        assert deleted > 0
        with sqlite3.connect(db_path) as raw:
            tables = [
                row[0]
                for row in raw.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                )
            ]
            assert all(
                raw.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] == 0
                for table in tables
            )
            # Business-rule triggers survive the purge.
            assert raw.execute(
                "SELECT COUNT(*) FROM sqlite_master "
                "WHERE type = 'trigger' AND name = 'bookings_delete_requires_cancelled'"
            ).fetchone()[0] == 1

        SetupService.init_db(connection, people_csv)
    finally:
        session.close()

    assert _counts(db_path) == seeded
