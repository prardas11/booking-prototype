"""Advance bookings whose resource became unavailable: alerts with suggestions, and the
Staff actions that close a resource or take it out of service (T2-05)."""

from datetime import date, datetime

from features.auth.permission_policy import PermissionPolicy
from features.bookings.booking_service import BookingService
from features.suggestions.alternative_finder import AlternativeFinder
from models.booking import Booking
from models.booking_alert import BookingAlert, ResourceSuggestion, UnavailableResource
from models.booking_requests import BookingUpdate
from models.errors import BookingError, ValidationError
from models.resource import Resource
from models.user import User
from repositories.availability_repository import AvailabilityRepository
from repositories.booking_repository import BookingRepository
from repositories.database import Connection, Database
from repositories.resource_repository import ResourceRepository

_STAFF_ONLY = "Only Staff can change resource availability."


class DisruptionService:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.availability = AvailabilityRepository(connection)
        self.bookings = BookingRepository(connection)
        self.resources = ResourceRepository(connection)
        self.finder = AlternativeFinder(connection)
        self.booking_service = BookingService(connection)

    # ------------------------------------------------------------ alerts

    @staticmethod
    def _message(booking: Booking, reason: str, note: str | None) -> str:
        if reason == "resource_inactive":
            return f"{booking.resource_name} is out of service."
        return f"{booking.resource_name} is closed that day" + (f" ({note})" if note else "") + "."

    def _alerts(self, rows, now: datetime) -> list[BookingAlert]:
        alerts = []
        for booking_id, reason, note in rows:
            booking = self.bookings.fetch_booking(booking_id)
            alerts.append(
                BookingAlert(
                    booking=booking,
                    reason=reason,
                    message=self._message(booking, reason, note),
                    suggestions=tuple(self.finder.alternatives_for(booking, now=now)),
                )
            )
        return alerts

    def my_alerts(self, user: User, *, now: datetime | None = None) -> list[BookingAlert]:
        """The user's own upcoming bookings (made by or for them) that need attention."""
        now = now or datetime.now()
        rows = self.availability.fetch_attention(today=now.date(), owner_id=user.user_id)
        return self._alerts(rows, now)

    def all_alerts(self, user: User, *, now: datetime | None = None) -> list[BookingAlert]:
        """Every affected upcoming booking, for Staff and the Manager (BR-02)."""
        PermissionPolicy.require(
            PermissionPolicy.can_read_all(user),
            "Only Staff and the Manager can see every affected booking.",
        )
        now = now or datetime.now()
        return self._alerts(self.availability.fetch_attention(today=now.date()), now)

    def visible_alerts(self, user: User, *, now: datetime | None = None) -> list[BookingAlert]:
        """Every affected booking for Staff and the Manager; a user's own otherwise (BR-02)."""
        if PermissionPolicy.can_read_all(user):
            return self.all_alerts(user, now=now)
        return self.my_alerts(user, now=now)

    def switch_resource(
        self, user: User, booking_id: int, suggestion: ResourceSuggestion
    ) -> Booking:
        """Move the booking to a suggestion, through the normal update rules and audit."""
        if suggestion.slot_id is not None:
            raise BookingError(
                "A session place can't be moved. Book the suggested session, then cancel "
                "this place."
            )
        return self.booking_service.update_booking(
            user,
            booking_id,
            BookingUpdate(
                resource_id=suggestion.resource_id,
                booking_date=date.fromisoformat(suggestion.booking_date),
                start_time=suggestion.start_time,
                end_time=suggestion.end_time,
            ),
        )

    # ----------------------------------------------------- Staff actions

    def _resource(self, resource_id: int) -> Resource:
        resource = next(
            (r for r in self.resources.fetch_resources() if r.resource_id == resource_id), None
        )
        if resource is None:
            raise ValidationError(["Choose a resource from the list."])
        return resource

    def close_for_day(
        self,
        user: User,
        resource_id: int,
        day: date,
        reason: str | None,
        *,
        today: date | None = None,
    ) -> int:
        """Close one resource on one date; return how many bookings that affects."""
        PermissionPolicy.require(PermissionPolicy.can_manage_availability(user), _STAFF_ONLY)
        today = today or date.today()
        if day < today:
            raise ValidationError(["Choose today or a later date."])
        resource = self._resource(resource_id)
        if self.availability.is_closed(resource_id, day):
            raise BookingError(f"{resource.name} is already closed on that date.")
        with Database.write_transaction(self.connection):
            self.availability.insert_closure(resource_id, day, (reason or "").strip() or None)
        return self.availability.count_booked(resource_id, on=day)

    def take_out_of_service(
        self, user: User, resource_id: int, *, today: date | None = None
    ) -> int:
        """Take a resource out of service; return how many upcoming bookings that affects."""
        PermissionPolicy.require(PermissionPolicy.can_manage_availability(user), _STAFF_ONLY)
        resource = self._resource(resource_id)
        if not resource.is_active:
            raise BookingError(f"{resource.name} is already out of service.")
        with Database.write_transaction(self.connection):
            self.availability.set_resource_active(resource_id, False)
        return self.availability.count_booked(resource_id, from_date=today or date.today())

    def reopen_day(self, user: User, resource_id: int, day: date) -> None:
        PermissionPolicy.require(PermissionPolicy.can_manage_availability(user), _STAFF_ONLY)
        with Database.write_transaction(self.connection):
            removed = self.availability.delete_closure(resource_id, day)
        if removed == 0:
            raise BookingError("That resource is not closed on that date.")

    def return_to_service(self, user: User, resource_id: int) -> None:
        PermissionPolicy.require(PermissionPolicy.can_manage_availability(user), _STAFF_ONLY)
        self._resource(resource_id)
        with Database.write_transaction(self.connection):
            self.availability.set_resource_active(resource_id, True)

    def closure_reason(self, resource_id: int, day: date) -> str | None:
        """Why the resource is closed that date ("" if no reason given), or None if open."""
        return self.availability.closure_reason(resource_id, day)

    def unavailability(
        self, user: User, *, today: date | None = None
    ) -> list[UnavailableResource]:
        """Current closures and out-of-service resources, for Staff."""
        PermissionPolicy.require(PermissionPolicy.can_manage_availability(user), _STAFF_ONLY)
        return self.availability.fetch_unavailability(today=today or date.today())
