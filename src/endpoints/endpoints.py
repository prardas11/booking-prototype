"""Every operation the frontend may call, plus the request/response shapes.

The frontend imports only this module (and the shared ``models`` and ``config``).
Business rules live in ``features``; nothing here talks to the database directly.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import config
from features.analytics.analytics_service import AnalyticsService
from features.auth.auth_service import AuthService
from features.auth.directory_check import DirectoryCheck
from features.auth.oidc_sign_in_service import OidcSignInService
from features.auth.sign_in_flow_service import SignInFlowService
from features.auth.permission_policy import PermissionPolicy
from features.auth.registration_service import RegistrationService
from features.bookings.booking_service import BookingService
from features.bookings.reference_service import ReferenceService
from features.resource_access.access_request_service import AccessRequestService
from features.bookings.slot_calendar import SlotCalendar
from features.retention.retention_service import RetentionService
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
from models.sign_in import DirectoryStatus, PendingSignIn
from models.retention import (
    RetentionChoice,
    RetentionNotice,
    RetentionRunSummary,
    RetentionStatus,
)
from models.resource_access import SpecialResourceAccessOption, SpecialResourceAccessRequest
from models.session_slot import SessionSlot
from models.user import User


@dataclass(frozen=True)
class AuthAccess:
    can_create_booking: bool
    can_book_for_others: bool
    can_view_analytics: bool
    can_export: bool
    can_record_attendance: bool
    can_view_retention: bool
    can_request_special_resource_access: bool
    can_review_special_resource_access: bool
    can_manage_availability: bool


@dataclass(frozen=True)
class BookingAccess:
    can_read: bool
    can_update: bool
    can_cancel: bool
    can_delete: bool


class Endpoints:
    """One instance per unit of work (a Streamlit rerun or a modal dialog)."""

    # Set by the app to ``lambda: st.connection(...).session``; used by ``Endpoints()``
    # (e.g. modal dialogs) so every unit of work shares the configured database.
    _session_factory: Callable[[], Any] | None = None

    def __init__(self, db_path: Path | None = None, *, connection=None, session=None) -> None:
        self._setup = SetupService(Path(db_path or config.DB_PATH))
        if session is None and connection is None and db_path is None:
            factory = Endpoints._session_factory
            session = factory() if factory is not None else None
        if session is not None:
            connection = SetupService.wrap_session(session)
        self._connection = connection if connection is not None else self._setup.connect()
        self._auth = AuthService(self._connection)
        self._registration = RegistrationService(self._connection)
        self._sign_in = SignInFlowService(self._connection)
        self._oidc = OidcSignInService(self._connection)
        self._directory = DirectoryCheck(self._connection)
        self._bookings = BookingService(self._connection)
        self._reference = ReferenceService(self._connection)
        self._access_requests = AccessRequestService(self._connection)
        self._suggestions = SuggestionService(self._connection)
        self._availability = AvailabilityFinder(self._connection)
        self._analytics = AnalyticsService(self._connection)
        self._retention = RetentionService(self._connection)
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
        """Create, migrate and populate a local SQLite file when needed."""
        SetupService(Path(db_path)).ensure_database(Path(dataset_path))

    @classmethod
    def use_sessions(cls, factory: Callable[[], Any] | None) -> None:
        """Make ``Endpoints()`` open its unit of work on ``factory()`` (a SQLAlchemy session)."""
        cls._session_factory = factory

    @staticmethod
    def init_db(session, dataset_path: Path) -> None:
        """Idempotently create the schema; seed a fresh or purged database."""
        SetupService.init_db(SetupService.wrap_session(session), Path(dataset_path))

    @staticmethod
    def purge_database(session) -> int:
        """Delete all rows from all app tables (development only; the caller checks)."""
        return SetupService.purge(SetupService.wrap_session(session))

    # -------------------------------------------------------------- auth

    def current_user(self, user_id: int | None) -> User | None:
        """Resolve the session: directory-linked, active, role unchanged. Never a demo account."""
        return self._sign_in.session_user(user_id)

    def start_sign_in(self, institutional_id: str, password: str) -> PendingSignIn | None:
        """Step 1: ID + password + directory check, then email a code and link.

        ``None`` means the ID or password is wrong (or locked). Raises ``SignInError``
        when the directory check fails.
        """
        return self._sign_in.start_password_sign_in(institutional_id, password)

    def verify_sign_in_code(self, challenge_id: str, code: str) -> User:
        """Step 2 with the emailed 6-digit code. Raises ``ChallengeError``."""
        return self._sign_in.complete_with_code(challenge_id, code)

    def sign_in_with_link(self, token: str) -> User:
        """Step 2 with the emailed one-time link (``?auth_token=``)."""
        return self._sign_in.complete_with_link(token)

    def resend_sign_in_code(self, challenge_id: str) -> PendingSignIn:
        return self._sign_in.resend_code(challenge_id)

    def sign_in_with_identity(self, claims: Mapping[str, Any]) -> User:
        """Google/Microsoft sign-in: map ``st.user`` claims to an account after the
        directory check. Raises ``OidcSignInError``."""
        return self._oidc.sign_in_with_claims(claims)

    def register_account(
        self, institutional_id: str, email: str, password: str, full_name: str = ""
    ) -> PendingSignIn:
        """Add a new person to the registry (role from the ID's first digit), create the
        account, then email a verification code and link."""
        user = self._registration.register_account(institutional_id, email, password, full_name)
        return self._sign_in.start_email_verification(user)

    def demo_accounts(self) -> list[User]:
        """Seeded Student / Staff / Manager demo accounts (empty when mock login is off)."""
        return self._sign_in.demo_accounts()

    def mock_sign_in(self, identifier: str) -> User:
        """Mock login with no password: a demo ID, or any registry ID mapped to its person."""
        return self._sign_in.mock_sign_in(identifier)

    @staticmethod
    def mock_login_enabled() -> bool:
        return config.MOCK_LOGIN_ENABLED

    def directory_status(self, user: User) -> DirectoryStatus | None:
        """What the mock directory says about this user (for the sidebar badge)."""
        return self._directory.status_for(user)

    @staticmethod
    def oidc_provider_labels() -> dict[str, str]:
        return dict(config.OIDC_PROVIDER_LABELS)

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
            can_view_retention=PermissionPolicy.can_view_retention(user),
            can_manage_availability=PermissionPolicy.can_manage_availability(user),
            can_request_special_resource_access=(
                PermissionPolicy.can_request_special_resource_access(user)
            ),
            can_review_special_resource_access=(
                PermissionPolicy.can_review_special_resource_access(user)
            ),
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

    def bookable_resources(
        self, user: User, *, active_only: bool = False
    ) -> list[Resource]:
        return self._reference.list_bookable_resources(user, active_only=active_only)

    def restricted_resource_access_options(
        self, user: User
    ) -> list[SpecialResourceAccessOption]:
        return self._reference.list_restricted_resource_access_options(user)

    def request_special_resource_access(
        self, user: User, department_id: int
    ) -> SpecialResourceAccessRequest:
        return self._access_requests.request_access(user, department_id)

    def my_special_resource_access_requests(
        self, user: User
    ) -> list[SpecialResourceAccessRequest]:
        return self._access_requests.list_my_requests(user)

    def pending_special_resource_access_requests(
        self, user: User
    ) -> list[SpecialResourceAccessRequest]:
        return self._access_requests.list_pending_requests(user)

    def review_special_resource_access_request(
        self, user: User, request_id: int, *, approve: bool
    ) -> SpecialResourceAccessRequest:
        return self._access_requests.review_request(user, request_id, approve=approve)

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

    def visible_booking_alerts(self, user: User) -> list[BookingAlert]:
        """Affected bookings this user may see: all for Staff/Manager, own for students."""
        return self._disruption.visible_alerts(user)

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

    def closure_reason(self, resource_id: int, day: date) -> str | None:
        """None if the resource is open that date; else the closure reason ("" if none)."""
        return self._disruption.closure_reason(resource_id, day)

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

    # --------------------------------------------------------- retention

    def retention_notice_for(self, user: User) -> RetentionNotice | None:
        """The user's open retention notice, if their bookings are due for review."""
        return self._retention.pending_notice(user)

    def reply_to_retention_notice(
        self, user: User, notice_id: int, choice: RetentionChoice
    ) -> RetentionNotice:
        return self._retention.respond(user, notice_id, choice)

    def retention_status(self, user: User, today: date | None = None) -> RetentionStatus:
        """Counts of open and settled retention notices (Manager only)."""
        return self._retention.status(user, today)

    def run_retention(self, today: date | None = None) -> RetentionRunSummary:
        """Scheduled system action: apply due notices, then issue new ones. Not a user action."""
        return self._retention.run(today)
