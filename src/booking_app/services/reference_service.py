"""Reference data for forms and filters."""

from datetime import date, datetime

from booking_app import repositories
from booking_app.models import Resource, SessionSlot, User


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
    return repositories.fetch_users(connection)


def list_students(connection: repositories.Connection) -> list[User]:
    return repositories.fetch_users(connection, role="Student")


def booking_date_bounds(connection: repositories.Connection):
    return repositories.fetch_booking_date_bounds(connection)


def list_session_slots(
    connection: repositories.Connection,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    resource_id: int | None = None,
) -> list[SessionSlot]:
    """Timetabled sessions with seat counts. Holds no attendee details."""
    return repositories.fetch_session_slots(
        connection, start_date=start_date, end_date=end_date, resource_id=resource_id
    )


def list_upcoming_session_slots(
    connection: repositories.Connection,
    *,
    now: datetime | None = None,
    resource_id: int | None = None,
) -> list[SessionSlot]:
    """Sessions that have not started yet, soonest first."""
    now = now or datetime.now()
    today = now.date().isoformat()
    current_time = f"{now.hour:02d}:{now.minute:02d}"
    return [
        slot
        for slot in list_session_slots(
            connection, start_date=now.date(), resource_id=resource_id
        )
        if slot.session_date > today or slot.start_time >= current_time
    ]


def get_session_slot(
    connection: repositories.Connection, slot_id: int
) -> SessionSlot | None:
    return repositories.fetch_session_slot(connection, slot_id)
