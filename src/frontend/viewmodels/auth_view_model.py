"""Presentation-facing operations for account and session workflows."""

from endpoints.endpoints import AuthAccess, BookingAccess, Endpoints
from models.booking import Booking
from models.errors import RegistrationError
from models.user import User

__all__ = ["AuthViewModel", "AuthAccess", "BookingAccess", "RegistrationError"]


class AuthViewModel:
    RegistrationError = RegistrationError

    def __init__(self, api: Endpoints) -> None:
        self.api = api

    def current_user(self, institutional_id: str | None) -> User | None:
        """Resolve the current session identity."""
        return self.api.current_user(institutional_id)

    def sign_in(self, institutional_id: str, password: str) -> User | None:
        """Authenticate a Warwick account."""
        return self.api.sign_in(institutional_id, password)

    def register_account(self, institutional_id: str, email: str, password: str) -> User:
        """Register an eligible Warwick directory record."""
        return self.api.register_account(institutional_id, email, password)

    def demo_accounts(self) -> list[User]:
        """Seeded demo accounts for the demo sign-in view."""
        return self.api.demo_accounts()

    @staticmethod
    def access_for(user: User) -> AuthAccess:
        """Role capabilities required to render navigation and actions."""
        return Endpoints.access_for(user)

    @staticmethod
    def booking_access_for(user: User, booking: Booking) -> BookingAccess:
        """Booking-specific capabilities without exposing permission rules to views."""
        return Endpoints.booking_access_for(user, booking)

    @staticmethod
    def owns_booking(user: User, booking: Booking) -> bool:
        return Endpoints.owns_booking(user, booking)

    @staticmethod
    def invalid_sign_in_message() -> str:
        return Endpoints.invalid_sign_in_message()
