"""Every operation the frontend may call, plus the request/response shapes.

The frontend imports only this module (and the shared ``models`` and ``config``).
Business rules live in ``features``; nothing here talks to the database directly.
"""

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import config
from features.analytics.analytics_service import AnalyticsService
from features.auth.auth_service import AuthService
from features.auth.permission_policy import PermissionPolicy
from features.auth.registration_service import RegistrationService
from features.bookings.booking_service import BookingService
from features.bookings.reference_service import ReferenceService
from features.bookings.slot_calendar import SlotCalendar
from features.setup.setup_service import SetupService
from features.suggestions.availability_finder import AvailabilityFinder
from features.suggestions.disruption_service import DisruptionService
from features.suggestions.suggestion_service import SuggestionService
from models.analytics_report import AnalyticsReport
from models.booking import Booking
from models.booking_alert import BookingAlert, ResourceSuggestion, UnavailableResource
from models.booking_requests import BookingFilters, BookingInput, BookingUpdate
from models.date_range import DateRange
from models.resource import Resource
from models.session_slot import SessionSlot
from models.user import User


@dataclass(frozen=True)
class AuthAccess:
    can_create_booking: bool
    can_book_for_others: bool
    can_view_analytics: bool
    can_export: bool
    can_record_attendance: bool
    can_manage_availability: bool


@dataclass(frozen=True)
class BookingAccess:
    can_read: bool
    can_update: bool
    can_cancel: bool
    can_delete: bool


class Endpoints:
    """One instance per unit of work (a Streamlit rerun or a modal dialog)."""

    def __init__(self, db_path: Path | None = None, *, connection=None) -> None:
        self._setup = SetupService(Path(db_path or config.DB_PATH))
        self._connection = connection if connection is not None else self._setup.connect()
        self._auth = AuthService(self._connection)
        self._registration = RegistrationService(self._connection)
        self._bookings = BookingService(self._connection)
        self._reference = ReferenceService(self._connection)
        self._suggestions = SuggestionService(self._connection)
        self._availability = AvailabilityFinder(self._connection)
        self._analytics = AnalyticsService(self._connection)
        self._disruption = DisruptionService(self._connection)

    def __enter__(self) -> "Endpoints":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def close(self) -> None:
        self._connection.close()

    # ------------------------------------------------------------- setup

    @staticmethod
    def ensure_database(db_path: Path, dataset_path: Path) -> None:
        """Create, migrate and populate the database when needed."""
        SetupService(Path(db_path)).ensure_database(Path(dataset_path))

    # -------------------------------------------------------------- auth

    def current_user(self, institutional_id: str | None) -> User | None:
        """Resolve the current session identity."""
        if not institutional_id:
            return None
        return self._auth.authenticate_demo(institutional_id)

    def sign_in(self, institutional_id: str, password: str) -> User | None:
        return self._auth.authenticate(institutional_id, password)

    def register_account(self, institutional_id: str, email: str, password: str) -> User:
        return self._registration.register_account(institutional_id, email, password)

    def demo_accounts(self) -> list[User]:
        return self._reference.list_login_users()

    @staticmethod
    def invalid_sign_in_message() -> str:
        return AuthService.invalid_login_message()

    @staticmethod
    def access_for(user: User) -> AuthAccess:
        """Role capabilities needed to render navigation and actions."""
        return AuthAccess(
            can_create_booking=PermissionPolicy.can_create(user),
            can_book_for_others=PermissionPolicy.can_book_for_others(user),
            can_view_analytics=PermissionPolicy.can_view_analytics(user),
            can_export=PermissionPolicy.can_export(user),
            can_record_attendance=PermissionPolicy.can_record_attendance(user),
            can_manage_availability=PermissionPolicy.can_manage_availability(user),
        )

    @staticmethod
    def booking_access_for(user: User, booking: Booking) -> BookingAccess:
        return BookingAccess(
            can_read=PermissionPolicy.can_read(user, booking),
            can_update=PermissionPolicy.can_update(user, booking),
            can_cancel=PermissionPolicy.can_cancel(user, booking),
            can_delete=PermissionPolicy.can_delete(user, booking),
        )

    @staticmethod
    def owns_booking(user: User, booking: Booking) -> bool:
        return PermissionPolicy.owns(user, booking)

    # ---------------------------------------------------------- bookings

    def create_booking(self, user: User, data: BookingInput) -> Booking:
        return self._bookings.create_booking(user, data)

    def update_booking(self, user: User, booking_id: int, changes: BookingUpdate) -> Booking:
        return self._bookings.update_booking(user, booking_id, changes)

    def cancel_booking(self, user: User, booking_id: int) -> Booking:
        return self._bookings.cancel_booking(user, booking_id)

    def delete_booking(self, user: User, booking_id: int) -> None:
        self._bookings.delete_booking(user, booking_id)

    def record_attendance(self, user: User, booking_id: int, outcome: str) -> Booking:
        return self._bookings.update_booking(user, booking_id, BookingUpdate(status=outcome))

    def resources(self, *, active_only: bool = False) -> list[Resource]:
        return self._reference.list_resources(active_only=active_only)

    def students(self) -> list[User]:
        return self._reference.list_students()

    def departments(self) -> list[str]:
        return self._reference.list_departments()

    def courses(self) -> list[str]:
        return self._reference.list_courses()

    def session_slots(
        self,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
        resource_id: int | None = None,
    ) -> list[SessionSlot]:
        """Timetabled sessions with seat counts (no attendee details)."""
        return self._reference.list_session_slots(
            start_date=start_date, end_date=end_date, resource_id=resource_id
        )

    def upcoming_session_slots(
        self, *, now: datetime | None = None, resource_id: int | None = None
    ) -> list[SessionSlot]:
        """Sessions that have not started yet, soonest first."""
        return self._reference.list_upcoming_session_slots(now=now, resource_id=resource_id)

    def session_slot(self, slot_id: int) -> SessionSlot | None:
        return self._reference.get_session_slot(slot_id)

    def booking_date_bounds(self) -> tuple[date, date] | None:
        return self._reference.booking_date_bounds()

    def daily_booking_counts(self) -> dict[date, int]:
        """Bookings per date, for choosing a sensible analytics period."""
        return self._reference.daily_booking_counts()

    # ------------------------------------------------------- suggestions

    def search_bookings(self, user: User, filters: BookingFilters | None = None) -> list[Booking]:
        return self._suggestions.search_bookings(user, filters)

    def get_booking(self, user: User, booking_id: int) -> Booking | None:
        return self._suggestions.get_booking(user, booking_id)

    def busy_intervals(
        self, resource_id: int, booking_date: date, *, exclude_booking_id: int | None = None
    ) -> list[tuple[str, str]]:
        return self._availability.busy_intervals(
            resource_id, booking_date, exclude_booking_id=exclude_booking_id
        )

    @staticmethod
    def available_start_times(
        busy: list[tuple[str, str]], earliest: str | None = None
    ) -> list[str]:
        return AvailabilityFinder.free_start_times(busy, earliest)

    @staticmethod
    def available_end_times(start: str, busy: list[tuple[str, str]]) -> list[str]:
        return AvailabilityFinder.free_end_times(start, busy)

    # ------------------------------------- unavailable resources (T2-05)

    def booking_alerts(self, user: User) -> list[BookingAlert]:
        """The user's own upcoming bookings whose resource is now unavailable."""
        return self._disruption.my_alerts(user)

    def all_booking_alerts(self, user: User) -> list[BookingAlert]:
        return self._disruption.all_alerts(user)

    def switch_booking_resource(
        self, user: User, booking_id: int, suggestion: ResourceSuggestion
    ) -> Booking:
        return self._disruption.switch_resource(user, booking_id, suggestion)

    def close_resource_for_day(
        self, user: User, resource_id: int, day: date, reason: str | None
    ) -> int:
        return self._disruption.close_for_day(user, resource_id, day, reason)

    def take_resource_out_of_service(self, user: User, resource_id: int) -> int:
        return self._disruption.take_out_of_service(user, resource_id)

    def reopen_resource_day(self, user: User, resource_id: int, day: date) -> None:
        self._disruption.reopen_day(user, resource_id, day)

    def return_resource_to_service(self, user: User, resource_id: int) -> None:
        self._disruption.return_to_service(user, resource_id)

    def resource_unavailability(self, user: User) -> list[UnavailableResource]:
        return self._disruption.unavailability(user)

    # ---------------------------------------------------------- calendar

    @staticmethod
    def latest_bookable_date(today: date) -> date:
        return SlotCalendar.latest_bookable_date(today)

    @staticmethod
    def booking_times() -> list[str]:
        return SlotCalendar.slot_times()

    @staticmethod
    def round_up_to_slot(minute: int) -> str:
        return SlotCalendar.format_minutes(-(-minute // config.SLOT_MINUTES) * config.SLOT_MINUTES)

    @staticmethod
    def minutes_from_time(value: str) -> int:
        return SlotCalendar.to_minutes(value)

    @staticmethod
    def time_from_minutes(value: int) -> str:
        return SlotCalendar.format_minutes(value)

    # --------------------------------------------------------- analytics

    def analytics_report(self, user: User, period: DateRange) -> AnalyticsReport:
        return self._analytics.build_report(user, period)

    @staticmethod
    def export_tables(report: AnalyticsReport, user: User):
        return AnalyticsService.export_tables(report, user)

    @staticmethod
    def export_columns() -> dict[str, list[str]]:
        from features.analytics.analytics_service import EXPORT_COLUMNS

        return EXPORT_COLUMNS
