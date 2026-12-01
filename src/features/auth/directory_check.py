"""Mock university directory check: is this person an active Student, Staff or Manager?

``warwick_people`` stands in for the real directory (LDAP / Microsoft Graph). Every
sign-in, by Google/Microsoft or by password + email code, asks it three things:

1. Is the person listed?
2. Are they active?
3. Is their directory role (Student / Staff / Manager) the role on their account?

For emails the directory has never seen, ``mock_role_for_email`` decides a role so new
Staff and Managers can be tried out (it's a mock): emails listed in
``MOCK_MANAGER_EMAILS`` / ``MOCK_STAFF_EMAILS``, then the email name prefix
(``manager.…`` / ``staff.…``), otherwise Student.
"""

import config
from models.errors import DirectoryRejected
from models.sign_in import DirectoryStatus
from models.user import Role, User, WarwickPerson
from repositories.department_repository import DepartmentRepository
from repositories.user_repository import UserRepository

NOT_FOUND_MESSAGE = "This email is not in the university directory."
NOT_ACTIVE_MESSAGE = "Your university account is not an active student, staff or manager account."


class DirectoryCheck:
    def __init__(self, connection) -> None:
        self.connection = connection
        self.users = UserRepository(connection)
        self.departments = DepartmentRepository(connection)

    # ------------------------------------------------------------ rules

    @staticmethod
    def is_valid_email(email: str) -> bool:
        return bool(config.EMAIL_PATTERN.fullmatch(email.strip()))

    @staticmethod
    def mock_role_for_email(email: str) -> Role:
        """Role the mock directory gives a person it has never seen."""
        email = email.strip().lower()
        if email in config.MOCK_MANAGER_EMAILS:
            return "Manager"
        if email in config.MOCK_STAFF_EMAILS:
            return "Staff"
        name = email.partition("@")[0]
        if name.startswith(config.MOCK_MANAGER_PREFIXES):
            return "Manager"
        if name.startswith(config.MOCK_STAFF_PREFIXES):
            return "Staff"
        return "Student"

    # ----------------------------------------------------------- checks

    def find_by_email(self, email: str) -> WarwickPerson | None:
        return self.users.fetch_warwick_person_by_email(email.strip().lower())

    def require_active(self, institutional_id: str) -> WarwickPerson:
        person = self.users.fetch_warwick_person(institutional_id)
        if person is None:
            raise DirectoryRejected(NOT_FOUND_MESSAGE)
        if not person.active:
            raise DirectoryRejected(NOT_ACTIVE_MESSAGE)
        return person

    def verify_account(self, user: User) -> WarwickPerson:
        """Active, and the directory role is the account's role (Student/Staff/Manager)."""
        person = self.require_active(user.institutional_id)
        if person.role != user.role:
            raise DirectoryRejected(
                f"The directory lists you as {person.role}, but this account is "
                f"{user.role}. Ask an administrator to update your account."
            )
        return person

    def status_for(self, user: User) -> DirectoryStatus | None:
        """Directory view of a signed-in user, for display."""
        person = self.users.fetch_warwick_person(user.institutional_id)
        if person is None:
            return None
        return DirectoryStatus(
            institutional_id=person.institutional_id,
            role=person.role,
            active=person.active,
            source="directory",
        )

    # ---------------------------------------------------------- enrol

    @staticmethod
    def role_for_id(institutional_id: str) -> Role | None:
        """Mock registry rule: the first digit of a 7-digit ID gives the role."""
        if not config.WARWICK_USER_ID_PATTERN.fullmatch(institutional_id):
            return None
        return config.REGISTRY_ROLE_BY_ID_PREFIX.get(institutional_id[0])

    def email_in_use(self, email: str) -> bool:
        """The email belongs to a registry person or to any account (demo included)."""
        return self.users.email_in_use(email.strip().lower())

    def add_person(
        self,
        institutional_id: str,
        email: str,
        first_name: str,
        last_name: str,
        role: Role,
    ) -> WarwickPerson:
        """Add an active person to the mock registry (``warwick_people``).

        Must run inside the caller's write transaction.
        """
        departments, courses = self.departments.fetch_warwick_reference_ids()
        department_name = config.WARWICK_DEPARTMENT_CODES[config.AUTO_ENROL_DEPARTMENT_CODE]
        department_id = departments.get(department_name)
        course_id = None
        course_code = None
        if role == "Student":
            course_code = config.AUTO_ENROL_COURSE_CODE
            course_name, _ = config.WARWICK_COURSE_CODES[course_code]
            course_id = courses.get((course_name, department_name))
        if department_id is None or (role == "Student" and course_id is None):
            raise DirectoryRejected("The default department or course is not set up.")
        person = WarwickPerson(
            institutional_id=institutional_id,
            email=email.strip().lower(),
            first_name=first_name,
            last_name=last_name,
            role=role,
            department_code=config.AUTO_ENROL_DEPARTMENT_CODE,
            course_code=course_code,
            active=True,
            department_id=department_id,
            course_id=course_id,
        )
        self.users.insert_warwick_people([person])
        return person

    def enrol(self, email: str, first_name: str, last_name: str) -> WarwickPerson:
        """Add a person with the mock role for their email and the next free ID.

        Must run inside the caller's write transaction.
        """
        role = self.mock_role_for_email(email)
        low, high = config.AUTO_ENROL_ID_RANGES[role]
        current_max = self.users.max_warwick_person_id(low, high)
        next_id = low + 1 if current_max is None else current_max + 1
        if next_id > high:
            raise DirectoryRejected(f"No free {role} IDs are left in the mock directory.")
        return self.add_person(f"{next_id:07d}", email, first_name, last_name, role)
