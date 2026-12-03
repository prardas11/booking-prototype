"""Presentation-facing orchestration for booking workflows."""

from contextlib import contextmanager
from datetime import date, datetime
from typing import Iterator

from endpoints.endpoints import Endpoints
from models.booking import Booking
from models.booking_requests import BookingFilters, BookingInput, BookingUpdate
from models.resource import Resource
from models.resource_access import SpecialResourceAccessOption, SpecialResourceAccessRequest
from models.session_slot import SessionSlot
from models.user import User


class BookingViewModel:
    def __init__(self, api: Endpoints) -> None:
        self.api = api

    def search_bookings(self, user: User, filters: BookingFilters | None = None) -> list[Booking]:
        return self.api.search_bookings(user, filters)

    def get_booking(self, user: User, booking_id: int) -> Booking | None:
        return self.api.get_booking(user, booking_id)

    def home_bookings(self, user: User, today: date) -> list[Booking]:
        """Today's and future bookings relevant to the signed-in user's home view."""
        bookings = self.search_bookings(user, BookingFilters(start_date=today, status="Booked"))
        if user.role == "Staff":
            return [b for b in bookings if self.api.owns_booking(user, b)]
        return bookings

    def my_bookings(self, user: User) -> list[Booking]:
        """All bookings the user made or that were made for them, any status."""
        bookings = self.search_bookings(user, BookingFilters())
        if user.role == "Staff":
            return [b for b in bookings if self.api.owns_booking(user, b)]
        return bookings

    def create_booking(self, user: User, data: BookingInput) -> Booking:
        return self.api.create_booking(user, data)

    def update_booking(self, user: User, booking_id: int, changes: BookingUpdate) -> Booking:
        return self.api.update_booking(user, booking_id, changes)

    def cancel_booking(self, user: User, booking_id: int) -> Booking:
        return self.api.cancel_booking(user, booking_id)

    def delete_booking(self, user: User, booking_id: int) -> None:
        self.api.delete_booking(user, booking_id)

    def record_attendance(self, user: User, booking_id: int, outcome: str) -> Booking:
        return self.api.record_attendance(user, booking_id, outcome)

    def busy_intervals(
        self, resource_id: int, booking_date: date, *, exclude_booking_id: int | None = None
    ) -> list[tuple[str, str]]:
        return self.api.busy_intervals(
            resource_id, booking_date, exclude_booking_id=exclude_booking_id
        )

    def resources(self, *, active_only: bool = False) -> list[Resource]:
        return self.api.resources(active_only=active_only)

    def bookable_resources(
        self, user: User, *, active_only: bool = False
    ) -> list[Resource]:
        return self.api.bookable_resources(user, active_only=active_only)

    def restricted_resource_access_options(
        self, user: User
    ) -> list[SpecialResourceAccessOption]:
        return self.api.restricted_resource_access_options(user)

    def request_special_resource_access(
        self, user: User, department_id: int
    ) -> SpecialResourceAccessRequest:
        return self.api.request_special_resource_access(user, department_id)

    def students(self) -> list[User]:
        return self.api.students()

    def session_slots(
        self,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
        resource_id: int | None = None,
    ) -> list[SessionSlot]:
        return self.api.session_slots(
            start_date=start_date, end_date=end_date, resource_id=resource_id
        )

    def upcoming_session_slots(
        self, *, now: datetime | None = None, resource_id: int | None = None
    ) -> list[SessionSlot]:
        return self.api.upcoming_session_slots(now=now, resource_id=resource_id)

    def session_slot(self, slot_id: int) -> SessionSlot | None:
        return self.api.session_slot(slot_id)

    def session_places(self, user: User, slot_id: int) -> list[Booking]:
        """Places in one session that this user may see: students only see their own (BR-02)."""
        return self.search_bookings(user, BookingFilters(slot_id=slot_id))

    def departments(self) -> list[str]:
        return self.api.departments()

    def courses(self) -> list[str]:
        return self.api.courses()

    @staticmethod
    def available_start_times(
        busy: list[tuple[str, str]], earliest: str | None = None
    ) -> list[str]:
        return Endpoints.available_start_times(busy, earliest)

    @staticmethod
    def available_end_times(start: str, busy: list[tuple[str, str]]) -> list[str]:
        return Endpoints.available_end_times(start, busy)

    @staticmethod
    def latest_bookable_date(today: date) -> date:
        return Endpoints.latest_bookable_date(today)

    @staticmethod
    def booking_times() -> list[str]:
        return Endpoints.booking_times()

    @staticmethod
    def round_up_to_slot(minute: int) -> str:
        return Endpoints.round_up_to_slot(minute)

    @staticmethod
    def minutes_from_time(value: str) -> int:
        return Endpoints.minutes_from_time(value)

    @staticmethod
    def time_from_minutes(value: int) -> str:
        return Endpoints.time_from_minutes(value)

    @staticmethod
    @contextmanager
    def dialog_api() -> Iterator[Endpoints]:
        """Open a fresh unit-of-work for Streamlit modal reruns."""
        api = Endpoints()
        try:
            yield api
        finally:
            api.close()
