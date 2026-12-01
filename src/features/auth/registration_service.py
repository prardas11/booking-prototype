"""Warwick account registration."""

import config
from features.auth.password_hasher import PasswordHasher
from models.errors import RegistrationError
from models.user import User, WarwickPerson
from repositories.database import Connection, Database
from repositories.user_repository import UserRepository


class RegistrationService:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.users = UserRepository(connection)

    def _validate_registration(
        self, institutional_id: str, email: str, password: str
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

        person = self.users.fetch_warwick_person(institutional_id)
        if person is None:
            raise RegistrationError("This university ID is not on the current Warwick directory.")
        if not person.active:
            raise RegistrationError("This Warwick account is not currently active.")
        if person.email.casefold() != email.casefold():
            raise RegistrationError("The email does not match the record for this university ID.")
        if self.users.registered_person_exists(institutional_id):
            raise RegistrationError("An account already exists for this university ID.")
        if len(password) < config.PASSWORD_MIN_LENGTH:
            raise RegistrationError("Use a password with at least 12 characters.")
        local_part = email.rsplit("@", 1)[0]
        if local_part.casefold() in password.casefold():
            raise RegistrationError("Your password must not contain your email address name.")
        return person

    def register_account(self, institutional_id: str, email: str, password: str) -> User:
        """Register an active Warwick person with the role assigned by the directory."""
        institutional_id = institutional_id.strip()
        email = email.strip().lower()
        person = self._validate_registration(institutional_id, email, password)
        password_hash = PasswordHasher.hash(password)

        with Database.write_transaction(self.connection):
            person = self._validate_registration(institutional_id, email, password)
            user_id = self.users.insert_registered_person(person, password_hash)
            self.users.insert_auth_audit(
                "REGISTER",
                actor_user_id=user_id,
                student_id=institutional_id if person.role == "Student" else None,
                institutional_id=institutional_id,
                summary="Warwick account registered",
            )
        user = self.users.fetch_user(user_id)
        if user is None:
            raise RuntimeError("Registered Warwick account could not be reloaded.")
        return user

    def register_student(self, student_id: str, email: str, password: str) -> User:
        """Compatibility wrapper for callers registering student directory records."""
        person = self.users.fetch_warwick_person(student_id.strip())
        if person is not None and person.role != "Student":
            raise RegistrationError("This university ID is not a student record.")
        return self.register_account(student_id, email, password)
