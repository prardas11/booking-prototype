"""Reference data for forms and filters."""

import sqlite3

from booking_app import repositories
from booking_app.models import Resource, User


def list_resources(connection: sqlite3.Connection, *, active_only: bool = False) -> list[Resource]:
    return repositories.fetch_resources(connection, active_only=active_only)


def list_departments(connection: sqlite3.Connection) -> list[str]:
    return repositories.fetch_departments(connection)


def list_courses(connection: sqlite3.Connection) -> list[str]:
    return repositories.fetch_courses(connection)


def list_login_users(connection: sqlite3.Connection) -> list[User]:
    """Seeded synthetic accounts offered on the simulated login."""
    return repositories.fetch_users(connection)


def list_students(connection: sqlite3.Connection) -> list[User]:
    return repositories.fetch_users(connection, role="Student")


def booking_date_bounds(connection: sqlite3.Connection):
    return repositories.fetch_booking_date_bounds(connection)
