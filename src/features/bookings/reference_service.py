"""Reference data for forms and filters."""

from models.resource import Resource
from models.user import User
from features.auth.permission_policy import PermissionPolicy
from models.resource_access import SpecialResourceAccessOption
from repositories.booking_repository import BookingRepository
from repositories.database import Connection
from repositories.department_repository import DepartmentRepository
from repositories.resource_repository import ResourceRepository
from repositories.user_repository import UserRepository


class ReferenceService:
    def __init__(self, connection: Connection) -> None:
        self.users = UserRepository(connection)
        self.departments = DepartmentRepository(connection)
        self.resources = ResourceRepository(connection)
        self.bookings = BookingRepository(connection)

    def list_resources(self, *, active_only: bool = False) -> list[Resource]:
        return self.resources.fetch_resources(active_only=active_only)

    def list_bookable_resources(
        self, user: User, *, active_only: bool = False
    ) -> list[Resource]:
        resources = self.resources.fetch_resources(active_only=active_only)
        if user.role != "Student":
            return resources
        special_departments = self.resources.special_resource_department_names()
        access_departments = self.resources.student_special_access_department_names(
            user.user_id
        )
        return [
            resource
            for resource in resources
            if PermissionPolicy.can_access_special_resource(
                user,
                is_special=resource.department in special_departments,
                student_has_access=resource.department in access_departments,
            )
        ]

    def list_restricted_resource_access_options(
        self, user: User
    ) -> list[SpecialResourceAccessOption]:
        if not PermissionPolicy.can_request_special_resource_access(user):
            return []
        access_departments = self.resources.student_special_access_department_names(
            user.user_id
        )
        return [
            option
            for option in self.resources.special_resource_access_options()
            if option.department_name not in access_departments
        ]

    def list_departments(self) -> list[str]:
        return self.departments.fetch_departments()

    def list_courses(self) -> list[str]:
        return self.departments.fetch_courses()

    def list_login_users(self) -> list[User]:
        """Seeded synthetic accounts offered on the simulated login."""
        return self.users.fetch_demo_users()

    def list_students(self) -> list[User]:
        return self.users.fetch_users(role="Student")

    def booking_date_bounds(self):
        return self.bookings.fetch_booking_date_bounds()

    def daily_booking_counts(self):
        return self.bookings.fetch_daily_booking_counts()
