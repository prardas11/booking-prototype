"""Role permission matrix (BR-01 to BR-07)."""

from models.booking import Booking
from models.errors import PermissionDenied
from models.user import User


class PermissionPolicy:
    @staticmethod
    def owns(user: User, booking: Booking) -> bool:
        """A booking belongs to a user who made it or for whom it was made."""
        return user.user_id in (booking.user_id, booking.booked_for_user_id)

    @staticmethod
    def can_create(user: User) -> bool:
        """Return whether the user's role can create bookings."""
        return user.role in ("Student", "Staff")

    @staticmethod
    def can_access_special_resource(
        user: User, *, is_special: bool, student_has_access: bool
    ) -> bool:
        """Students need an access-list entry; other roles retain existing access."""
        return not is_special or user.role != "Student" or student_has_access

    @staticmethod
    def can_request_special_resource_access(user: User) -> bool:
        return user.role == "Student"

    @staticmethod
    def can_review_special_resource_access(user: User) -> bool:
        return user.role in ("Staff", "Manager")

    @staticmethod
    def can_book_for_others(user: User) -> bool:
        """Return whether the user's role can book on another person's behalf."""
        return user.role == "Staff"

    @staticmethod
    def can_read(user: User, booking: Booking) -> bool:
        """Return whether the user may view this booking."""
        return user.role in ("Staff", "Manager") or PermissionPolicy.owns(user, booking)

    @staticmethod
    def can_read_all(user: User) -> bool:
        """Return whether the user may view all bookings."""
        return user.role in ("Staff", "Manager")

    @staticmethod
    def can_update(user: User, booking: Booking) -> bool:
        """Return whether the user may update this booking."""
        return user.role == "Staff" or (
            user.role == "Student" and PermissionPolicy.owns(user, booking)
        )

    @staticmethod
    def can_cancel(user: User, booking: Booking) -> bool:
        """Return whether the user may cancel this booking."""
        return PermissionPolicy.can_update(user, booking)

    @staticmethod
    def can_record_attendance(user: User) -> bool:
        """Return whether the user may record attendance."""
        return user.role == "Staff"

    @staticmethod
    def can_delete(user: User, booking: Booking) -> bool:
        """Return whether the user may delete this cancelled booking."""
        return user.role == "Staff" and booking.status == "Cancelled"

    @staticmethod
    def can_view_analytics(user: User) -> bool:
        """Return whether the user may view analytics."""
        return user.role == "Manager"

    @staticmethod
    def can_export(user: User) -> bool:
        """Return whether the user may export reports."""
        return user.role == "Manager"

    @staticmethod
    def can_manage_availability(user: User) -> bool:
        """Return whether the user may close resources or take them out of service (T2-05)."""
        return user.role == "Staff"

    @staticmethod
    def can_view_retention(user: User) -> bool:
        """Return whether the user may see the retention status (counts only)."""
        return user.role == "Manager"

    @staticmethod
    def require(allowed: bool, message: str) -> None:
        """Raise PermissionDenied unless the requested action is allowed."""
        if not allowed:
            raise PermissionDenied(message)
