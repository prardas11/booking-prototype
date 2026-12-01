"""User-related records."""

from dataclasses import dataclass
from typing import Literal

Role = Literal["Student", "Staff", "Manager"]


@dataclass(frozen=True)
class User:
    user_id: int
    institutional_id: str
    display_name: str
    role: Role
    department: str
    course: str | None = None


@dataclass(frozen=True)
class WarwickStudent:
    student_id: str
    email: str
    first_name: str
    last_name: str
    department_code: str
    course_code: str
    year_of_study: int
    enrolment_status: str
    department_id: int
    course_id: int


@dataclass(frozen=True)
class WarwickPerson:
    institutional_id: str
    email: str
    first_name: str
    last_name: str
    role: Role
    department_code: str
    course_code: str | None
    active: bool
    department_id: int
    course_id: int | None
