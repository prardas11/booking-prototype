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
