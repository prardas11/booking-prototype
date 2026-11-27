"""Simulated login and the role permission matrix (BR-01 to BR-07)."""

from booking_app import repositories
from booking_app.models import Booking, User


class PermissionDenied(Exception):
    """The user's role does not allow the requested action."""


def authenticate(
    connection: repositories.Connection, institutional_id: str
) -> User | None:
    """Simulated login: look up a seeded user by institutional ID. No password."""
    return repositories.fetch_user_by_institutional_id(
        connection, institutional_id.strip().upper()
    )


def owns(user: User, booking: Booking) -> bool:
    """A booking belongs to a user who made it or for whom it was made."""
    return user.user_id in (booking.user_id, booking.booked_for_user_id)


def can_create(user: User) -> bool:
    """Return whether the user's role can create bookings."""
    return user.role in ("Student", "Staff")


def can_book_for_others(user: User) -> bool:
    """Return whether the user's role can book on another person's behalf."""
    return user.role == "Staff"


def can_read(user: User, booking: Booking) -> bool:
    """Return whether the user may view this booking."""
    return user.role in ("Staff", "Manager") or owns(user, booking)


def can_read_all(user: User) -> bool:
    """Return whether the user may view all bookings."""
    return user.role in ("Staff", "Manager")


def can_update(user: User, booking: Booking) -> bool:
    """Return whether the user may update this booking."""
    return user.role == "Staff" or (user.role == "Student" and owns(user, booking))


def can_cancel(user: User, booking: Booking) -> bool:
    """Return whether the user may cancel this booking."""
    return can_update(user, booking)


def can_record_attendance(user: User) -> bool:
    """Return whether the user may record attendance."""
    return user.role == "Staff"


def can_delete(user: User, booking: Booking) -> bool:
    """Return whether the user may delete this cancelled booking."""
    return user.role == "Staff" and booking.status == "Cancelled"


def can_view_analytics(user: User) -> bool:
    """Return whether the user may view analytics."""
    return user.role == "Manager"


def can_export(user: User) -> bool:
    """Return whether the user may export reports."""
    return user.role == "Manager"


def require(allowed: bool, message: str) -> None:
    """Raise PermissionDenied unless the requested action is allowed."""
    if not allowed:
        raise PermissionDenied(message)
