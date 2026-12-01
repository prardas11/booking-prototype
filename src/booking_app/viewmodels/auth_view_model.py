"""Presentation-facing operations for account and session workflows."""

from dataclasses import dataclass
from typing import Any

from booking_app import auth
from booking_app.models import Booking, User
from booking_app.services import reference_service, registration_service

RegistrationError = registration_service.RegistrationError


@dataclass(frozen=True)
class AuthAccess:
    can_create_booking: bool
    can_book_for_others: bool
    can_view_analytics: bool
    can_export: bool
    can_record_attendance: bool


@dataclass(frozen=True)
class BookingAccess:
    can_read: bool
    can_update: bool
    can_cancel: bool
    can_delete: bool


def current_user(
    connection: Any, institutional_id: str | None
) -> User | None:
    """Resolve the current session identity."""
    if not institutional_id:
        return None
    return auth.authenticate(connection, institutional_id)


def sign_in(
    connection: Any, institutional_id: str, password: str
) -> User | None:
    """Authenticate a Warwick account."""
    return registration_service.authenticate(connection, institutional_id, password)


def register_account(
    connection: Any, institutional_id: str, email: str, password: str
) -> User:
    """Register an eligible Warwick directory record."""
    return registration_service.register_account(
        connection, institutional_id, email, password
    )


def demo_accounts(connection: Any) -> list[User]:
    """Return seeded demo accounts for the demo sign-in view."""
    return reference_service.list_login_users(connection)


def access_for(user: User) -> AuthAccess:
    """Provide role capabilities required to render navigation and actions."""
    return AuthAccess(
        can_create_booking=auth.can_create(user),
        can_book_for_others=auth.can_book_for_others(user),
        can_view_analytics=auth.can_view_analytics(user),
        can_export=auth.can_export(user),
        can_record_attendance=auth.can_record_attendance(user),
    )


def booking_access_for(user: User, booking: Booking) -> BookingAccess:
    """Provide booking-specific capabilities without exposing permission rules to views."""
    return BookingAccess(
        can_read=auth.can_read(user, booking),
        can_update=auth.can_update(user, booking),
        can_cancel=auth.can_cancel(user, booking),
        can_delete=auth.can_delete(user, booking),
    )


def owns_booking(user: User, booking: Booking) -> bool:
    return auth.owns(user, booking)


def invalid_sign_in_message() -> str:
    return registration_service.invalid_login_message()
