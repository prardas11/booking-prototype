"""Presentation-facing special-resource access request operations."""

from endpoints.endpoints import Endpoints
from models.resource_access import SpecialResourceAccessRequest
from models.user import User


class ResourceAccessViewModel:
    def __init__(self, api: Endpoints) -> None:
        self.api = api

    def my_requests(self, user: User) -> list[SpecialResourceAccessRequest]:
        return self.api.my_special_resource_access_requests(user)

    def pending_requests(self, user: User) -> list[SpecialResourceAccessRequest]:
        return self.api.pending_special_resource_access_requests(user)

    def request_access(
        self, user: User, department_id: int
    ) -> SpecialResourceAccessRequest:
        return self.api.request_special_resource_access(user, department_id)

    def review_request(
        self, user: User, request_id: int, *, approve: bool
    ) -> SpecialResourceAccessRequest:
        return self.api.review_special_resource_access_request(
            user, request_id, approve=approve
        )
