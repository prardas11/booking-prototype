import sqlite3
from pathlib import Path
from datetime import date, timedelta

import pytest

from models.booking_requests import BookingInput
from repositories.database import Database
from repositories.user_repository import UserRepository


def next_weekday(weekday: int, after_days: int = 7) -> date:
    """A date at least ``after_days`` ahead that falls on ``weekday`` (0 = Monday)."""
    day = date.today() + timedelta(days=after_days)
    while day.weekday() != weekday:
        day += timedelta(days=1)
    return day


def booking_input(
    day: date,
    start: str = "10:00",
    end: str = "11:00",
    resource_id: int = 1,
    reason: str = "Study",
    **extra,
) -> BookingInput:
    return BookingInput(
        resource_id=resource_id,
        booking_date=day,
        start_time=start,
        end_time=end,
        reason=reason,
        **extra,
    )


@pytest.fixture
def app_db():
    """In-memory database with two resources and one user of each role (plus a second student)."""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    Database(Path(":memory:")).initialize(connection)
    connection.executescript(
        """
        INSERT INTO department (department_id, department_name) VALUES
            (1, 'Engineering'), (2, 'Arts and Humanities');
        INSERT INTO course (course_id, course_name, department_id) VALUES
            (1, 'Engineering Design', 1), (2, 'History and Culture', 2);
        INSERT INTO locations (location_id, location_name, location_type) VALUES
            (1, 'Main Library', 'Room'), (2, 'Main Library', 'Room');
        INSERT INTO resources (
            resource_id, location_id, resource_type_id, department_id, name, capacity,
            weekend_open, open_time, close_time
        ) VALUES
            (1, 1, (SELECT resource_type_id FROM resource_type WHERE resource_type_name = 'Study Room'),
             1, 'Study Room 1', 4, 1, '08:00', '20:00'),
            (2, 2, (SELECT resource_type_id FROM resource_type WHERE resource_type_name = 'Computer Lab'),
             1, 'Computer Lab 1', 20, 0, '08:00', '20:00');
        INSERT INTO users (
            user_id, department_id, user_institutional_id, user_display_name,
            user_email, user_type, course_id
        ) VALUES
            (1, 1, 'STU000001', 'Synthetic Student 001', 's1@example.edu', 'Student', 1),
            (2, 2, 'STU000002', 'Synthetic Student 002', 's2@example.edu', 'Student', 2),
            (3, 1, 'STF000001', 'Synthetic Staff 001', 'f1@example.edu', 'Staff', NULL),
            (4, 1, 'MGR000001', 'Synthetic Manager 001', 'm1@example.edu', 'Manager', NULL);
        """
    )
    connection.commit()
    yield connection
    connection.close()


@pytest.fixture
def users(app_db):
    return {
        name: UserRepository(app_db).fetch_user_by_institutional_id(code)
        for name, code in (
            ("student", "STU000001"),
            ("other_student", "STU000002"),
            ("staff", "STF000001"),
            ("manager", "MGR000001"),
        )
    }


@pytest.fixture
def future_weekday():
    return next_weekday(2)  # a Wednesday at least a week ahead


def make_slot(
    connection,
    day: date,
    start: str = "09:00",
    end: str = "10:00",
    max_attendees: int = 10,
    resource_id: int = 1,
) -> int:
    """Insert a timetabled session slot and return its slot_id."""
    slot_id = connection.execute(
        """
        INSERT INTO session_slot (resource_id, session_date, start_time, end_time, max_attendees)
        VALUES (?, ?, ?, ?, ?)
        """,
        (resource_id, day.isoformat(), start, end, max_attendees),
    ).lastrowid
    connection.commit()
    return slot_id


def add_resource(
    connection,
    resource_id: int,
    name: str,
    resource_type: str,
    capacity: int,
    *,
    weekend_open: int = 1,
    open_time: str = "08:00",
    close_time: str = "20:00",
) -> int:
    """Insert an extra resource (in its own location) and return its resource_id."""
    connection.execute(
        "INSERT INTO locations (location_id, location_name, location_type) VALUES (?, ?, 'Room')",
        (resource_id, f"Building {resource_id}"),
    )
    connection.execute(
        """
        INSERT INTO resources (
            resource_id, location_id, resource_type_id, department_id, name, capacity,
            weekend_open, open_time, close_time
        )
        VALUES (?, ?, (SELECT resource_type_id FROM resource_type WHERE resource_type_name = ?),
                1, ?, ?, ?, ?, ?)
        """,
        (resource_id, resource_id, resource_type, name, capacity, weekend_open, open_time, close_time),
    )
    connection.commit()
    return resource_id


def close_resource(connection, resource_id: int | None, day: date, reason: str = "Maintenance") -> None:
    """Record a closure for one resource (or every resource when resource_id is None)."""
    connection.execute(
        "INSERT INTO resource_closure (closure_date, resource_id, reason) VALUES (?, ?, ?)",
        (day.isoformat(), resource_id, reason),
    )
    connection.commit()
