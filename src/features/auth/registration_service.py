"""Registration of new people: adds them to the mock registry and creates their account.

Mock registry rules (``warwick_people``):
- The ID must be new. An ID already in the registry is refused (that person signs in).
- The email must be new: not used by a registry person or by any account.
- The role comes from the ID's first digit: 1 = Student, 2 = Staff, 3 = Manager.
- The new person is added as active, then the account is created with a password.
The sign-in flows then check, at every sign-in, that the person is active and the role
on the account still matches the registry.
"""

import config
from features.auth.directory_check import DirectoryCheck
from features.auth.password_hasher import PasswordHasher
from models.errors import RegistrationError
from models.user import Role, User
from repositories.auth_repository import AuthRepository
from repositories.database import Connection, Database
from repositories.user_repository import UserRepository

ID_RULE_MESSAGE = (
    "Enter a new 7-digit ID: starting with 1 for a student, 2 for staff or 3 for a manager."
)


class RegistrationService:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.users = UserRepository(connection)
        self.events = AuthRepository(connection)
        self.directory = DirectoryCheck(connection)

    @staticmethod
    def _split_name(full_name: str, email: str) -> tuple[str, str]:
        parts = full_name.split()
        if not parts:  # no name given: derive one from the email, e.g. sam.person@ -> Sam Person
            parts = [
                part.capitalize()
                for part in email.partition("@")[0].replace(".", " ").replace("_", " ").split()
            ]
        first = parts[0] if parts else "New"
        last = " ".join(parts[1:]) or "-"
        return first, last

    def _validate(self, institutional_id: str, email: str, password: str) -> Role:
        role = DirectoryCheck.role_for_id(institutional_id)
        if role is None:
            raise RegistrationError(ID_RULE_MESSAGE)
        if not DirectoryCheck.is_valid_email(email):
            raise RegistrationError("Enter a valid email address.")
        if self.users.fetch_warwick_person(institutional_id) is not None:
            raise RegistrationError(
                "This ID is already in the registry. Sign in instead, or choose a new ID."
            )
        if self.directory.email_in_use(email):
            raise RegistrationError(
                "This email is already registered. Sign in instead, or use another email."
            )
        if len(password) < config.PASSWORD_MIN_LENGTH:
            raise RegistrationError("Use a password with at least 12 characters.")
        local_part = email.rsplit("@", 1)[0]
        if local_part.casefold() in password.casefold():
            raise RegistrationError("Your password must not contain your email address name.")
        return role

    def register_account(
        self,
        institutional_id: str,
        email: str,
        password: str,
        full_name: str = "",
    ) -> User:
        """Add a new person to the registry (role from the ID) and create their account."""
        institutional_id = institutional_id.strip()
        email = email.strip().lower()
        self._validate(institutional_id, email, password)
        password_hash = PasswordHasher.hash(password)
        first, last = self._split_name(full_name.strip(), email)

        with Database.write_transaction(self.connection):
            role = self._validate(institutional_id, email, password)
            person = self.directory.add_person(institutional_id, email, first, last, role)
            self.events.insert_event(
                "DIRECTORY_ENROLLED",
                user_id=None,
                institutional_id=institutional_id,
                summary=f"Mock registry: new active {role} added at registration",
            )
            user_id = self.users.insert_registered_person(person, password_hash)
            self.users.insert_auth_audit(
                "REGISTER",
                actor_user_id=user_id,
                student_id=institutional_id if role == "Student" else None,
                institutional_id=institutional_id,
                summary=f"{role} account registered",
            )
        user = self.users.fetch_user(user_id)
        if user is None:
            raise RuntimeError("Registered account could not be reloaded.")
        return user

    def register_student(
        self, student_id: str, email: str, password: str, full_name: str = ""
    ) -> User:
        """Register a new student (the ID must start with 1)."""
        if DirectoryCheck.role_for_id(student_id.strip()) != "Student":
            raise RegistrationError("Student IDs are 7 digits starting with 1.")
        return self.register_account(student_id, email, password, full_name)
