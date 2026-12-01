"""Presentation-facing operations for sign-in, registration and session workflows."""

from collections.abc import Mapping
from typing import Any

from endpoints.endpoints import AuthAccess, BookingAccess, Endpoints
from models.booking import Booking
from models.errors import (
    ChallengeError,
    DirectoryRejected,
    OidcSignInError,
    RegistrationError,
    ResendTooSoon,
    SignInError,
)
from models.sign_in import DirectoryStatus, PendingSignIn
from models.user import User

__all__ = ["AuthViewModel", "AuthAccess", "BookingAccess", "RegistrationError"]


class AuthViewModel:
    RegistrationError = RegistrationError
    SignInError = SignInError
    DirectoryRejected = DirectoryRejected
    OidcSignInError = OidcSignInError
    ChallengeError = ChallengeError
    ResendTooSoon = ResendTooSoon
    PendingSignIn = PendingSignIn

    def __init__(self, api: Endpoints) -> None:
        self.api = api

    # ------------------------------------------------------------ session

    def current_user(self, user_id: int | None) -> User | None:
        """Resolve the session. Demo accounts and inactive people never resolve."""
        return self.api.current_user(user_id)

    def directory_status(self, user: User) -> DirectoryStatus | None:
        return self.api.directory_status(user)

    # --------------------------------------------------- password + email code

    def start_sign_in(self, institutional_id: str, password: str) -> PendingSignIn | None:
        """Step 1. ``None`` = wrong ID or password. Raises ``SignInError`` on directory failure."""
        return self.api.start_sign_in(institutional_id, password)

    def verify_code(self, challenge_id: str, code: str) -> User:
        return self.api.verify_sign_in_code(challenge_id, code)

    def sign_in_with_link(self, token: str) -> User:
        return self.api.sign_in_with_link(token)

    def resend_code(self, challenge_id: str) -> PendingSignIn:
        return self.api.resend_sign_in_code(challenge_id)

    def register_account(
        self, institutional_id: str, email: str, password: str, full_name: str = ""
    ) -> PendingSignIn:
        """Add a new person to the registry and create the account; a code is emailed."""
        return self.api.register_account(institutional_id, email, password, full_name)

    # --------------------------------------------------------- mock login

    def demo_accounts(self) -> list[User]:
        """Seeded demo accounts for the demo sign-in panel."""
        return self.api.demo_accounts()

    def mock_sign_in(self, identifier: str) -> User:
        return self.api.mock_sign_in(identifier)

    @staticmethod
    def mock_login_enabled() -> bool:
        return Endpoints.mock_login_enabled()

    # ------------------------------------------------------ Google/Microsoft

    def sign_in_with_identity(self, claims: Mapping[str, Any]) -> User:
        return self.api.sign_in_with_identity(claims)

    @staticmethod
    def provider_labels() -> dict[str, str]:
        return Endpoints.oidc_provider_labels()

    # ------------------------------------------------------- permissions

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
