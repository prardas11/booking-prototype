"""Read access to bookings, limited to what each role may see (BR-02, FR-11)."""

from booking_app import auth, repositories
from booking_app.models import Booking, BookingFilters, User


def search_bookings(
    connection: repositories.Connection,
    user: User,
    filters: BookingFilters | None = None,
) -> list[Booking]:
    owner_id = None if auth.can_read_all(user) else user.user_id
    return repositories.fetch_bookings(
        connection, filters or BookingFilters(), owner_id=owner_id
    )


def get_booking(
    connection: repositories.Connection, user: User, booking_id: int
) -> Booking | None:
    """The booking, or None if it does not exist or the user may not see it."""
    booking = repositories.fetch_booking(connection, booking_id)
    if booking is None or not auth.can_read(user, booking):
        return None
    return booking
