"""Warwick account registration and password authentication."""

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from booking_app import config, repositories
from booking_app.models import User, WarwickPerson

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_LENGTH = 64
_SALT_LENGTH = 16
_LOCKOUT_MESSAGE = "Invalid university ID, email or password"
_DUMMY_SALT = b"\x00" * _SALT_LENGTH


class RegistrationError(ValueError):
    """A registration input that fails an eligibility or password check."""


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(_SALT_LENGTH)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_LENGTH,
    )
    return (
        f"scrypt$n={_SCRYPT_N},r={_SCRYPT_R},p={_SCRYPT_P}$"
        f"{base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(digest).decode('ascii')}"
    )


def _verify_password(password: str, encoded_hash: str | None) -> bool:
    if not encoded_hash:
        return False
    try:
        algorithm, parameters, salt_text, digest_text = encoded_hash.split("$")
        if algorithm != "scrypt" or parameters != "n=16384,r=8,p=1":
            return False
        salt = base64.b64decode(salt_text, validate=True)
        expected = base64.b64decode(digest_text, validate=True)
        if len(salt) != _SALT_LENGTH or len(expected) != _SCRYPT_LENGTH:
            return False
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=_SCRYPT_N,
            r=_SCRYPT_R,
            p=_SCRYPT_P,
            dklen=_SCRYPT_LENGTH,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def _validate_registration(
    connection: repositories.Connection,
    institutional_id: str,
    email: str,
    password: str,
) -> WarwickPerson:
    if not config.WARWICK_USER_ID_PATTERN.fullmatch(institutional_id):
        raise RegistrationError("Enter a 7-digit Warwick university ID.")
    email_parts = email.split("@")
    if (
        len(email_parts) != 2
        or not email_parts[0]
        or email_parts[1].casefold() != "warwick.ac.uk"
    ):
        raise RegistrationError("Use your Warwick email address ending in @warwick.ac.uk.")

    person = repositories.fetch_warwick_person(connection, institutional_id)
    if person is None:
        raise RegistrationError(
            "This university ID is not on the current Warwick directory."
        )
    if not person.active:
        raise RegistrationError("This Warwick account is not currently active.")
    if person.email.casefold() != email.casefold():
        raise RegistrationError(
            "The email does not match the record for this university ID."
        )
    if repositories.registered_person_exists(connection, institutional_id):
        raise RegistrationError("An account already exists for this university ID.")
    if len(password) < config.PASSWORD_MIN_LENGTH:
        raise RegistrationError("Use a password with at least 12 characters.")
    local_part = email.rsplit("@", 1)[0]
    if local_part.casefold() in password.casefold():
        raise RegistrationError("Your password must not contain your email address name.")
    return person


def register_account(
    connection: repositories.Connection,
    institutional_id: str,
    email: str,
    password: str,
) -> User:
    """Register an active Warwick person with the role assigned by the directory."""
    institutional_id = institutional_id.strip()
    email = email.strip().lower()
    person = _validate_registration(connection, institutional_id, email, password)
    password_hash = _hash_password(password)

    with repositories.write_transaction(connection):
        person = _validate_registration(connection, institutional_id, email, password)
        user_id = repositories.insert_registered_person(
            connection,
            person,
            password_hash,
        )
        repositories.insert_auth_audit(
            connection,
            "REGISTER",
            actor_user_id=user_id,
            student_id=(
                institutional_id if person.role == "Student" else None
            ),
            institutional_id=institutional_id,
            summary="Warwick account registered",
        )
    user = repositories.fetch_user(connection, user_id)
    if user is None:
        raise RuntimeError("Registered Warwick account could not be reloaded.")
    return user


def register_student(
    connection: repositories.Connection,
    student_id: str,
    email: str,
    password: str,
) -> User:
    """Compatibility wrapper for callers registering student directory records."""
    person = repositories.fetch_warwick_person(connection, student_id.strip())
    if person is not None and person.role != "Student":
        raise RegistrationError("This university ID is not a student record.")
    user = register_account(connection, student_id, email, password)
    return user


def _valid_hash(password: str, stored_hash: str | None) -> bool:
    if stored_hash is None:
        _verify_password(password, _DUMMY_PASSWORD_HASH)
        return False
    return _verify_password(password, stored_hash)


def _dummy_password_hash() -> str:
    digest = hashlib.scrypt(
        b"invalid student password",
        salt=_DUMMY_SALT,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_LENGTH,
    )
    return (
        f"scrypt$n={_SCRYPT_N},r={_SCRYPT_R},p={_SCRYPT_P}$"
        f"{base64.b64encode(_DUMMY_SALT).decode('ascii')}$"
        f"{base64.b64encode(digest).decode('ascii')}"
    )


_DUMMY_PASSWORD_HASH = _dummy_password_hash()


def authenticate(
    connection: repositories.Connection,
    institutional_id: str,
    password: str,
    *,
    now: datetime | None = None,
) -> User | None:
    """Authenticate a registered Warwick person and persist lockouts."""
    institutional_id = institutional_id.strip()
    now = now or datetime.now()
    valid_id = bool(config.WARWICK_USER_ID_PATTERN.fullmatch(institutional_id))

    with repositories.write_transaction(connection):
        attempt = (
            repositories.fetch_login_attempt(connection, institutional_id)
            if valid_id
            else None
        )
        locked_until = datetime.fromisoformat(attempt[1]) if attempt and attempt[1] else None
        if locked_until is not None and locked_until > now:
            repositories.insert_auth_audit(
                connection,
                "LOGIN_FAILED",
                actor_user_id=None,
                student_id=None,
                institutional_id=institutional_id,
                summary="Warwick sign-in failed",
            )
            _verify_password(password, _DUMMY_PASSWORD_HASH)
            return None

        registered = (
            repositories.fetch_registered_person(connection, institutional_id)
            if valid_id
            else None
        )
        if registered is not None:
            user, stored_hash = registered
            password_matches = _valid_hash(password, stored_hash)
        else:
            user = None
            password_matches = _verify_password(password, _DUMMY_PASSWORD_HASH)

        if user is not None and password_matches:
            repositories.clear_login_attempt(connection, institutional_id)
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
            repositories.set_login_attempt(
                connection,
                institutional_id,
                failures,
                lock_time.isoformat(sep=" ", timespec="seconds") if lock_time else None,
            )

        repositories.insert_auth_audit(
            connection,
            "LOGIN_FAILED",
            actor_user_id=None,
            student_id=None,
            institutional_id=institutional_id if valid_id else None,
            summary="Warwick sign-in failed",
        )
    return None


def invalid_login_message() -> str:
    return _LOCKOUT_MESSAGE
