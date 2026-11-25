import sqlite3
from pathlib import Path

import pytest

from booking_app.db import get_connection, initialize_database


EXPECTED_TABLES = {
    "departments",
    "courses",
    "users",
    "resource_types",
    "resources",
    "booking_statuses",
    "bookings",
    "audit_log",
}


@pytest.fixture
def connection():
    connection = sqlite3.connect(":memory:")
    initialize_database(connection)
    yield connection
    connection.close()


def _insert_booking_prerequisites(connection):
    connection.execute(
        "INSERT INTO departments (name) VALUES (?)",
        ("Engineering",),
    )
    department_id = connection.execute(
        "SELECT id FROM departments WHERE name = ?",
        ("Engineering",),
    ).fetchone()[0]
    connection.execute(
        """
        INSERT INTO users (user_type, institutional_id, display_name, department_id)
        VALUES (?, ?, ?, ?)
        """,
        ("Student", "TEST001", "Test Student", department_id),
    )
    user_id = connection.execute(
        "SELECT id FROM users WHERE institutional_id = ?",
        ("TEST001",),
    ).fetchone()[0]
    resource_type_id = connection.execute(
        "SELECT id FROM resource_types WHERE name = ?",
        ("Study Room",),
    ).fetchone()[0]
    connection.execute(
        """
        INSERT INTO resources (name, resource_type_id, capacity)
        VALUES (?, ?, ?)
        """,
        ("Room 1", resource_type_id, 4),
    )
    resource_id = connection.execute(
        "SELECT id FROM resources WHERE name = ?",
        ("Room 1",),
    ).fetchone()[0]
    status_id = connection.execute(
        "SELECT id FROM booking_statuses WHERE name = ?",
        ("Booked",),
    ).fetchone()[0]
    return user_id, resource_id, status_id


def _insert_booking(
    connection,
    user_id,
    resource_id,
    status_id,
    start_time,
    end_time,
):
    connection.execute(
        """
        INSERT INTO bookings (
            user_id, resource_id, booking_date, start_time, end_time, status_id, reason
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            resource_id,
            "2026-04-15",
            start_time,
            end_time,
            status_id,
            "Study",
        ),
    )


def test_initializes_fresh_in_memory_database(connection):
    assert connection.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type = ? AND name = ?",
        ("table", "bookings"),
    ).fetchone()[0] == 1


def test_schema_creates_every_documented_table(connection):
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = ?",
            ("table",),
        )
    }

    assert EXPECTED_TABLES <= tables


def test_get_connection_enforces_foreign_keys(tmp_path: Path):
    connection = get_connection(tmp_path / "foreign-keys.sqlite3")
    try:
        initialize_database(connection)
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("SELECT 1 AS enabled").fetchone()["enabled"] == 1
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO courses (code, name, department_id) VALUES (?, ?, ?)",
                ("TEST101", "Test Course", 999),
            )
    finally:
        connection.close()


@pytest.mark.parametrize(
    ("start_time", "end_time"),
    [("10:00", "10:00"), ("11:00", "10:00")],
)
def test_booking_end_time_must_be_after_start_time(
    connection, start_time, end_time
):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)

    with pytest.raises(sqlite3.IntegrityError):
        _insert_booking(
            connection, user_id, resource_id, status_id, start_time, end_time
        )


def test_booking_statuses_contain_exactly_the_agreed_values(connection):
    statuses = {
        row[0]
        for row in connection.execute("SELECT name FROM booking_statuses")
    }

    assert statuses == {"Booked", "Cancelled", "Attended", "No-show"}


def test_overlap_trigger_rejects_overlap_and_allows_adjacent_booking(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    _insert_booking(connection, user_id, resource_id, status_id, "09:00", "10:00")

    with pytest.raises(sqlite3.IntegrityError, match="booking_conflict"):
        _insert_booking(
            connection, user_id, resource_id, status_id, "09:30", "10:30"
        )

    _insert_booking(connection, user_id, resource_id, status_id, "10:00", "11:00")
