"""Special-resource access requests and Staff/Manager review."""

from features.auth.permission_policy import PermissionPolicy
from models.errors import BookingError, PermissionDenied
from models.resource_access import SpecialResourceAccessRequest
from models.user import User
from repositories.database import Connection, Database
from repositories.resource_access_request_repository import ResourceAccessRequestRepository
from repositories.resource_repository import ResourceRepository


class AccessRequestService:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.resources = ResourceRepository(connection)
        self.requests = ResourceAccessRequestRepository(connection)

    def request_access(self, user: User, department_id: int) -> SpecialResourceAccessRequest:
        PermissionPolicy.require(
            PermissionPolicy.can_request_special_resource_access(user),
            "Only Students can request special-resource access.",
        )
        with Database.write_transaction(self.connection):
            if not self.resources.department_has_special_resources(department_id):
                raise BookingError("This is not a special resource department.")
            if self.resources.student_has_department_access(user.user_id, department_id):
                raise BookingError("You already have access to this department.")
            if self.requests.find_pending(user.user_id, department_id):
                raise BookingError("You already have a pending request for this department.")
            request_id = self.requests.create(user.user_id, department_id)
        return self.requests.fetch_by_id(request_id)

    def list_my_requests(self, user: User) -> list[SpecialResourceAccessRequest]:
        PermissionPolicy.require(
            PermissionPolicy.can_request_special_resource_access(user),
            "Only Students can view their special-resource access requests.",
        )
        return self.requests.fetch_for_user(user.user_id)

    def list_pending_requests(self, user: User) -> list[SpecialResourceAccessRequest]:
        PermissionPolicy.require(
            PermissionPolicy.can_review_special_resource_access(user),
            "Only Staff and Learning Resources Managers can review access requests.",
        )
        return self.requests.fetch_pending()

    def review_request(
        self, user: User, request_id: int, *, approve: bool
    ) -> SpecialResourceAccessRequest:
        PermissionPolicy.require(
            PermissionPolicy.can_review_special_resource_access(user),
            "Only Staff and Learning Resources Managers can review access requests.",
        )
        with Database.write_transaction(self.connection):
            request = self.requests.fetch_pending_by_id(request_id)
            if request is None:
                raise BookingError("This request has already been reviewed or does not exist.")
            if approve:
                self.resources.grant_special_resource_access(
                    request.department_id, request.requester_user_id
                )
            self.requests.set_decision(
                request_id,
                user.user_id,
                "Approved" if approve else "Denied",
            )
        return self.requests.fetch_by_id(request_id)
