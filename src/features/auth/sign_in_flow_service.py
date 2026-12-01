"""Two-step password sign-in (2FA by email) and email verification.

Step 1: university ID + password (``AuthService``, with lockout), then the mock
directory check (listed, active, same Student/Staff/Manager role), then a 6-digit code
and a one-time link are emailed. Step 2: either one. No session exists before step 2.
"""

from datetime import datetime

import config
from features.auth.auth_service import AuthService
from features.auth.directory_check import NOT_ACTIVE_MESSAGE, DirectoryCheck
from features.auth.email_code_service import EmailCodeService
from features.auth.email_notifier import EmailNotifier
from models.errors import ChallengeError, DirectoryRejected, EmailDeliveryError, SignInError
from models.sign_in import EmailMessage, PendingSignIn
from models.user import User
from repositories.auth_repository import AuthRepository
from repositories.database import Connection, Database
from repositories.user_repository import UserRepository


class SignInFlowService:
    def __init__(self, connection: Connection, notifier: EmailNotifier | None = None) -> None:
        self.connection = connection
        self.notifier = notifier
        self.users = UserRepository(connection)
        self.events = AuthRepository(connection)
        self.passwords = AuthService(connection)
        self.directory = DirectoryCheck(connection)
        self.codes = EmailCodeService(connection)

    @staticmethod
    def mask_email(email: str) -> str:
        local, _, domain = email.partition("@")
        shown = local[:2] if len(local) > 2 else local[:1]
        return f"{shown}{'•' * max(len(local) - len(shown), 1)}@{domain}"

    def _event(self, action: str, user_id: int | None, ident: str | None, summary: str) -> None:
        with Database.write_transaction(self.connection):
            self.events.insert_event(
                action, user_id=user_id, institutional_id=ident, summary=summary
            )

    # ---------------------------------------------------------- step 1

    def _send(self, user_id: int, purpose: str, now: datetime | None) -> PendingSignIn:
        contact = self.users.fetch_user_contact(user_id)
        if contact is None:
            raise SignInError("This account cannot sign in.")
        email, display_name = contact
        issued = self.codes.issue(user_id, purpose, now=now)
        action = "sign in" if purpose == "login" else "verify your email"
        minutes = config.EMAIL_CODE_TTL_MINUTES
        body = (
            f"Hello {display_name},\n\n"
            f"Your code to {action} is: {issued.code}\n\n"
            f"Or open this link once: {EmailCodeService.sign_in_link(issued.token)}\n\n"
            f"The code and link expire in {minutes} minutes. "
            "If you did not request this, ignore this email."
        )
        try:
            (self.notifier or EmailNotifier.current()).send(
                EmailMessage(
                    to=email,
                    subject=f"Your learning-resource booking code: {issued.code}",
                    body=body,
                )
            )
        except EmailDeliveryError as error:
            # Nobody received this code: drop it so the resend cooldown does not apply.
            with Database.write_transaction(self.connection):
                self.events.delete_challenge(issued.challenge_id)
            raise EmailDeliveryError(
                "Your account was created, but we couldn't send the verification email. "
                "Once email is working, sign in with your ID and password to get a new code."
                if purpose == "verify_email"
                else "We couldn't send your sign-in code. Please try again shortly."
            ) from error
        self._event(
            "OTP_SENT",
            user_id,
            self.users.fetch_user_directory_id(user_id),
            f"Email code sent ({purpose})",
        )
        return PendingSignIn(
            challenge_id=issued.challenge_id,
            purpose=purpose,
            email_hint=self.mask_email(email),
            expires_at=issued.expires_at,
        )

    def _check_directory(self, user: User) -> None:
        try:
            self.directory.verify_account(user)
        except DirectoryRejected as error:
            self._event("DIRECTORY_REJECTED", user.user_id, user.institutional_id, str(error))
            raise

    def start_password_sign_in(
        self, institutional_id: str, password: str, *, now: datetime | None = None
    ) -> PendingSignIn | None:
        """A pending sign-in after a correct password and directory check, else ``None``."""
        user = self.passwords.authenticate(institutional_id, password, now=now)
        if user is None:
            return None
        self._check_directory(user)
        return self._send(user.user_id, "login", now)

    def start_email_verification(
        self, user: User, *, now: datetime | None = None
    ) -> PendingSignIn:
        """Email a verification code and link to a newly registered account."""
        return self._send(user.user_id, "verify_email", now)

    def resend_code(self, challenge_id: str, *, now: datetime | None = None) -> PendingSignIn:
        challenge = self.codes.details(challenge_id)
        if challenge is None:
            raise SignInError("Start signing in again.")
        return self._send(challenge["user_id"], challenge["purpose"], now)

    # ---------------------------------------------------------- step 2

    def _finish(self, challenge: dict, now: datetime | None, how: str) -> User:
        user_id = challenge["user_id"]
        user = self.session_user(user_id)
        if user is None:
            raise SignInError(NOT_ACTIVE_MESSAGE)
        stamp = (now or datetime.now()).isoformat(sep=" ", timespec="seconds")
        with Database.write_transaction(self.connection):
            self.users.set_email_verified(user_id, stamp)
            self.events.insert_event(
                "LOGIN_SUCCEEDED",
                user_id=user_id,
                institutional_id=user.institutional_id,
                summary=f"{user.role} signed in with password and email {how}",
            )
        return user

    def complete_with_code(
        self, challenge_id: str, code: str, *, now: datetime | None = None
    ) -> User:
        try:
            challenge = self.codes.verify_code(challenge_id, code, now=now)
        except ChallengeError:
            details = self.codes.details(challenge_id)
            self._event(
                "OTP_FAILED", details["user_id"] if details else None, None, "Email code rejected"
            )
            raise
        return self._finish(challenge, now, "code")

    def complete_with_link(self, token: str, *, now: datetime | None = None) -> User:
        return self._finish(self.codes.verify_token(token, now=now), now, "link")

    # --------------------------------------------------------- session

    def session_user(self, user_id: int | None) -> User | None:
        """Resolve a session.

        Registry accounts must be active with the same role as the registry. Seeded demo
        accounts (no registry link) resolve only while mock login is enabled.
        """
        if user_id is None:
            return None
        user = self.users.fetch_session_user(user_id)
        if user is None:
            demo = self.users.fetch_user(user_id)
            is_demo = demo is not None and self.users.fetch_user_directory_id(user_id) is None
            return demo if is_demo and config.MOCK_LOGIN_ENABLED else None
        try:
            self.directory.verify_account(user)
        except DirectoryRejected:
            return None
        return user

    # ------------------------------------------------------- mock login

    def demo_accounts(self) -> list[User]:
        """Seeded synthetic Student / Staff / Manager accounts for the demo panel."""
        return self.users.fetch_demo_users() if config.MOCK_LOGIN_ENABLED else []

    def mock_sign_in(self, identifier: str) -> User:
        """Mock login without a password (prototype only).

        - A seeded demo ID (``STU000001``, ``STF…``, ``MGR…``) signs in as that account.
        - A 7-digit ID is mapped to the registry: the person must exist and be active,
          and their account (created on first use) must have the registry role.
        """
        if not config.MOCK_LOGIN_ENABLED:
            raise SignInError("Mock login is turned off.")
        identifier = identifier.strip().upper()
        demo = self.users.fetch_demo_user(identifier)
        if demo is not None:
            return demo
        person = self.users.fetch_warwick_person(identifier)
        if person is None:
            raise SignInError("This ID is not in the registry. Create an account first.")
        if not person.active:
            self._event("DIRECTORY_REJECTED", None, identifier, "Mock login: inactive person")
            raise DirectoryRejected(NOT_ACTIVE_MESSAGE)
        with Database.write_transaction(self.connection):
            user = self.users.fetch_registered_user_for_person(identifier)
            if user is None:
                user_id = self.users.insert_registered_person(
                    person, config.MOCK_LOGIN_PASSWORD_MARKER
                )
                self.users.insert_auth_audit(
                    "REGISTER",
                    actor_user_id=user_id,
                    student_id=None,
                    institutional_id=identifier,
                    summary=f"{person.role} account created by mock login",
                )
                user = self.users.fetch_user(user_id)
        self._check_directory(user)
        self._event(
            "LOGIN_SUCCEEDED",
            user.user_id,
            user.institutional_id,
            f"{user.role} signed in with mock login (no password)",
        )
        return user
