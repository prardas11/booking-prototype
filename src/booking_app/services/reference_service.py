"""Reference data for forms and filters."""

from booking_app import repositories
from booking_app.models import Resource, User


def list_resources(
    connection: repositories.Connection, *, active_only: bool = False
) -> list[Resource]:
    return repositories.fetch_resources(connection, active_only=active_only)


def list_departments(connection: repositories.Connection) -> list[str]:
    return repositories.fetch_departments(connection)


def list_courses(connection: repositories.Connection) -> list[str]:
    return repositories.fetch_courses(connection)


def list_login_users(connection: repositories.Connection) -> list[User]:
    """Seeded synthetic accounts offered on the simulated login."""
    return repositories.fetch_demo_users(connection)


def list_students(connection: repositories.Connection) -> list[User]:
    return repositories.fetch_users(connection, role="Student")


def booking_date_bounds(connection: repositories.Connection):
    return repositories.fetch_booking_date_bounds(connection)
