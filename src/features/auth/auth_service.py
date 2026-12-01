"""Password check with persisted lockouts (step 1 of the password + email-code sign-in)."""

from datetime import datetime, timedelta

import config
from features.auth.password_hasher import PasswordHasher
from models.user import User
from repositories.database import Connection, Database
from repositories.user_repository import UserRepository

_INVALID_LOGIN_MESSAGE = "Invalid university ID, email or password"
_DUMMY_PASSWORD_HASH = PasswordHasher.dummy_hash()


class AuthService:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.users = UserRepository(connection)

    def find_user(self, institutional_id: str) -> User | None:
        """Look up any user by institutional ID. Not a sign-in: no UI path calls this."""
        return self.users.fetch_user_by_institutional_id(institutional_id.strip().upper())

    def _check_password(self, password: str, stored_hash: str | None) -> bool:
        if stored_hash is None:
            PasswordHasher.verify(password, _DUMMY_PASSWORD_HASH)
            return False
        return PasswordHasher.verify(password, stored_hash)

    def authenticate(
        self, institutional_id: str, password: str, *, now: datetime | None = None
    ) -> User | None:
        """Authenticate a registered Warwick person and persist lockouts."""
        institutional_id = institutional_id.strip()
        now = now or datetime.now()
        valid_id = bool(config.WARWICK_USER_ID_PATTERN.fullmatch(institutional_id))

        with Database.write_transaction(self.connection):
            attempt = self.users.fetch_login_attempt(institutional_id) if valid_id else None
            locked_until = datetime.fromisoformat(attempt[1]) if attempt and attempt[1] else None
            if locked_until is not None and locked_until > now:
                self.users.insert_auth_audit(
                    "LOGIN_FAILED",
                    actor_user_id=None,
                    student_id=None,
                    institutional_id=institutional_id,
                    summary="Warwick sign-in failed",
                )
                PasswordHasher.verify(password, _DUMMY_PASSWORD_HASH)
                return None

            registered = self.users.fetch_registered_person(institutional_id) if valid_id else None
            if registered is not None:
                user, stored_hash = registered
                password_matches = self._check_password(password, stored_hash)
            else:
                user = None
                password_matches = PasswordHasher.verify(password, _DUMMY_PASSWORD_HASH)

            if user is not None and password_matches:
                self.users.clear_login_attempt(institutional_id)
                return user

            if valid_id:
                failures = attempt[0] if attempt else 0
                if locked_until is not None and locked_until <= now:
                    failures = 0
                failures += 1
                lock_time = (
                    now + timedelta(minutes=config.LOGIN_LOCKOUT_MINUTES)
                    if failures >= config.LOGIN_FAILURE_LIMIT
                    else None
                )
                self.users.set_login_attempt(
                    institutional_id,
                    failures,
                    lock_time.isoformat(sep=" ", timespec="seconds") if lock_time else None,
                )

            self.users.insert_auth_audit(
                "LOGIN_FAILED",
                actor_user_id=None,
                student_id=None,
                institutional_id=institutional_id if valid_id else None,
                summary="Warwick sign-in failed",
            )
        return None

    @staticmethod
    def invalid_login_message() -> str:
        return _INVALID_LOGIN_MESSAGE
