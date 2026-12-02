"""Special-resource access choices and request records."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SpecialResourceAccessOption:
    department_id: int
    department_name: str
    resource_names: tuple[str, ...]


@dataclass(frozen=True)
class SpecialResourceAccessRequest:
    request_id: int
    department_id: int
    department_name: str
    requester_user_id: int
    requester_institutional_id: str
    requester_name: str
    requester_department: str
    status: str
    requested_at: str
    reviewer_name: str | None
    reviewed_at: str | None
