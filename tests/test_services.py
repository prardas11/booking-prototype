from datetime import datetime, timedelta

from booking_app.models import BookingFilters, BookingInput
from booking_app.services import booking_service, reference_service, search_service
from conftest import make_slot


def _book(connection, user, day, start, booked_for=None, resource_id=1):
    end = f"{int(start[:2]) + 1:02d}:00"
    return booking_service.create_booking(
        connection, user,
        BookingInput(resource_id=resource_id, booking_date=day, start_time=start,
                     end_time=end, reason="Study", booked_for_user_id=booked_for),
    )


def test_students_only_see_their_own_bookings(app_db, users, future_weekday):
    mine = _book(app_db, users["student"], future_weekday, "09:00")
    for_me = _book(app_db, users["staff"], future_weekday, "10:00", booked_for=users["student"].user_id)
    theirs = _book(app_db, users["other_student"], future_weekday, "11:00")

    seen = {b.booking_id for b in search_service.search_bookings(app_db, users["student"])}
    assert seen == {mine.booking_id, for_me.booking_id}
    assert search_service.get_booking(app_db, users["student"], theirs.booking_id) is None

    for role in ("staff", "manager"):
        assert len(search_service.search_bookings(app_db, users[role])) == 3


def test_search_filters(app_db, users, future_weekday):
    _book(app_db, users["student"], future_weekday, "09:00")
    other = _book(app_db, users["other_student"], future_weekday, "09:00", resource_id=2)
    booking_service.cancel_booking(app_db, users["other_student"], other.booking_id)

    staff = users["staff"]
    assert [b.booking_id for b in search_service.search_bookings(app_db, staff, BookingFilters(status="Cancelled"))] == [other.booking_id]
    assert len(search_service.search_bookings(app_db, staff, BookingFilters(resource_id=2))) == 1
    assert len(search_service.search_bookings(app_db, staff, BookingFilters(department="Engineering"))) == 1
    assert len(search_service.search_bookings(app_db, staff, BookingFilters(course="History and Culture"))) == 1
    assert len(search_service.search_bookings(app_db, staff, BookingFilters(booking_id=other.booking_id))) == 1
    assert search_service.search_bookings(app_db, staff, BookingFilters(end_date=future_weekday.replace(year=2000))) == []


def test_reference_data(app_db):
    assert [r.name for r in reference_service.list_resources(app_db)] == ["Computer Lab 1", "Study Room 1"]
    assert reference_service.list_departments(app_db) == ["Arts and Humanities", "Engineering"]
    assert len(reference_service.list_students(app_db)) == 2
    assert reference_service.booking_date_bounds(app_db) is None


# ------------------------------------------- session slot listing (T2-02)


def test_upcoming_sessions_skip_past_and_already_started_ones(app_db):
    now = datetime(2030, 6, 5, 9, 15)  # a Wednesday, during the 09:00 session
    today = now.date()
    yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
    make_slot(app_db, yesterday, "13:00", "14:00")
    make_slot(app_db, today, "09:00", "10:00")
    later_today = make_slot(app_db, today, "13:00", "14:00")
    tomorrow_morning = make_slot(app_db, tomorrow, "09:00", "10:00")

    upcoming = reference_service.list_upcoming_session_slots(app_db, now=now)

    assert [slot.slot_id for slot in upcoming] == [later_today, tomorrow_morning]


def test_session_listing_shows_seats_left_without_attendee_details(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday, max_attendees=2)
    booking_service.create_booking(
        app_db, users["student"],
        BookingInput(resource_id=1, booking_date=future_weekday, start_time="09:00",
                     end_time="10:00", reason="Help", slot_id=slot_id),
    )

    [slot] = reference_service.list_upcoming_session_slots(app_db)

    assert (slot.resource_name, slot.max_attendees, slot.seats_taken, slot.seats_left) == (
        "Study Room 1", 2, 1, 1,
    )
    assert reference_service.get_session_slot(app_db, slot_id) == slot
    shown = " ".join(str(value) for value in vars(slot).values())
    assert "STU000001" not in shown and "Synthetic Student" not in shown


def test_session_listing_can_be_limited_to_one_resource(app_db, future_weekday):
    make_slot(app_db, future_weekday, resource_id=1)
    on_lab = make_slot(app_db, future_weekday, resource_id=2)

    listed = reference_service.list_upcoming_session_slots(app_db, resource_id=2)

    assert [slot.slot_id for slot in listed] == [on_lab]
    assert reference_service.get_session_slot(app_db, 999) is None
