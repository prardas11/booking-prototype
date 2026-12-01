"""Read access to bookings, limited to what each role may see (BR-02, FR-11)."""

from features.auth.permission_policy import PermissionPolicy
from models.booking import Booking
from models.booking_requests import BookingFilters
from models.user import User
from repositories.booking_repository import BookingRepository
from repositories.database import Connection


class SuggestionService:
    def __init__(self, connection: Connection) -> None:
        self.bookings = BookingRepository(connection)

    def search_bookings(self, user: User, filters: BookingFilters | None = None) -> list[Booking]:
        owner_id = None if PermissionPolicy.can_read_all(user) else user.user_id
        return self.bookings.fetch_bookings(filters or BookingFilters(), owner_id=owner_id)

    def get_booking(self, user: User, booking_id: int) -> Booking | None:
        """The booking, or None if it does not exist or the user may not see it."""
        booking = self.bookings.fetch_booking(booking_id)
        if booking is None or not PermissionPolicy.can_read(user, booking):
            return None
        return booking
