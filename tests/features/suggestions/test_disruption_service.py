"""DisruptionService: alerts with suggestions, switching, and Staff availability actions (T2-05)."""

from datetime import date, timedelta

import pytest

from conftest import add_resource, booking_input, close_resource
from features.bookings.booking_service import BookingService
from models.errors import BookingError, PermissionDenied, ValidationError
from repositories.booking_repository import BookingRepository


def _service(connection):
    from features.suggestions.disruption_service import DisruptionService

    return DisruptionService(connection)


def _book(app_db, user, day, start="10:00", end="12:00", resource_id=1):
    return BookingService(app_db).create_booking(
        user, booking_input(day, start, end, resource_id=resource_id)
    )


def test_a_user_sees_alerts_only_for_their_own_affected_bookings(app_db, users, future_weekday):
    add_resource(app_db, 3, "Study Room 2", "Study Room", 6)
    mine = _book(app_db, users["student"], future_weekday)
    _book(app_db, users["other_student"], future_weekday, "13:00", "14:00")
    close_resource(app_db, 1, future_weekday, "Flooded")

    [alert] = _service(app_db).my_alerts(users["student"])

    assert alert.booking.booking_id == mine.booking_id
    assert alert.reason == "closed_date"
    assert alert.message == "Study Room 1 is closed that day (Flooded)."
    assert alert.suggestions[0].resource_name == "Study Room 2"


def test_out_of_service_message_and_staff_overview(app_db, users, future_weekday):
    _book(app_db, users["student"], future_weekday)
    _book(app_db, users["other_student"], future_weekday, "13:00", "14:00")
    service = _service(app_db)

    service.take_out_of_service(users["staff"], 1)

    alerts = service.all_alerts(users["staff"])
    assert len(alerts) == 2
    assert alerts[0].message == "Study Room 1 is out of service."
    with pytest.raises(PermissionDenied):
        service.all_alerts(users["student"])


def test_switching_to_a_suggestion_moves_the_booking_and_clears_the_alert(app_db, users, future_weekday):
    add_resource(app_db, 3, "Study Room 2", "Study Room", 6)
    booking = _book(app_db, users["student"], future_weekday)
    close_resource(app_db, 1, future_weekday)
    service = _service(app_db)
    [alert] = service.my_alerts(users["student"])

    moved = service.switch_resource(users["student"], booking.booking_id, alert.suggestions[0])

    assert (moved.resource_name, moved.start_time, moved.end_time) == ("Study Room 2", "10:00", "12:00")
    assert service.my_alerts(users["student"]) == []
    audit = BookingRepository(app_db).fetch_audit_rows()
    assert [row["action"] for row in audit] == ["CREATE", "UPDATE"]


def test_a_suggestion_taken_by_someone_else_meanwhile_is_refused(app_db, users, future_weekday):
    add_resource(app_db, 3, "Study Room 2", "Study Room", 6)
    booking = _book(app_db, users["student"], future_weekday)
    close_resource(app_db, 1, future_weekday)
    service = _service(app_db)
    [alert] = service.my_alerts(users["student"])
    _book(app_db, users["other_student"], future_weekday, resource_id=3)  # takes it first

    with pytest.raises(BookingError, match="already booked"):
        service.switch_resource(users["student"], booking.booking_id, alert.suggestions[0])
    assert BookingRepository(app_db).fetch_booking(booking.booking_id).resource_id == 1


def test_only_the_owner_or_staff_can_switch(app_db, users, future_weekday):
    add_resource(app_db, 3, "Study Room 2", "Study Room", 6)
    booking = _book(app_db, users["student"], future_weekday)
    close_resource(app_db, 1, future_weekday)
    [alert] = _service(app_db).my_alerts(users["student"])

    with pytest.raises(BookingError):  # not found for someone who can't see it
        _service(app_db).switch_resource(users["other_student"], booking.booking_id, alert.suggestions[0])
    moved = _service(app_db).switch_resource(users["staff"], booking.booking_id, alert.suggestions[0])
    assert moved.resource_id == 3


def test_staff_close_a_resource_for_a_day_and_see_how_many_bookings_it_affects(
    app_db, users, future_weekday
):
    _book(app_db, users["student"], future_weekday)
    _book(app_db, users["other_student"], future_weekday, "13:00", "14:00")
    service = _service(app_db)

    affected = service.close_for_day(users["staff"], 1, future_weekday, "  Maintenance  ")

    assert affected == 2
    [item] = service.unavailability(users["staff"])
    assert (item.resource_name, item.closure_date, item.reason) == (
        "Study Room 1", future_weekday.isoformat(), "Maintenance",
    )
    with pytest.raises(BookingError, match="already closed"):
        service.close_for_day(users["staff"], 1, future_weekday, "Again")


def test_closing_a_past_date_is_refused(app_db, users):
    with pytest.raises(ValidationError, match="today or a later date"):
        _service(app_db).close_for_day(users["staff"], 1, date.today() - timedelta(days=1), "Late")


@pytest.mark.parametrize("role", ["student", "manager"])
def test_only_staff_change_availability(app_db, users, future_weekday, role):
    service = _service(app_db)
    with pytest.raises(PermissionDenied):
        service.close_for_day(users[role], 1, future_weekday, "No")
    with pytest.raises(PermissionDenied):
        service.take_out_of_service(users[role], 1)


def test_staff_can_undo_a_closure_and_bring_a_resource_back(app_db, users, future_weekday):
    _book(app_db, users["student"], future_weekday)
    service = _service(app_db)
    service.close_for_day(users["staff"], 1, future_weekday, "Maintenance")
    service.take_out_of_service(users["staff"], 2)

    service.reopen_day(users["staff"], 1, future_weekday)
    service.return_to_service(users["staff"], 2)

    assert service.unavailability(users["staff"]) == []
    assert service.my_alerts(users["student"]) == []
