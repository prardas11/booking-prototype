from datetime import date, datetime, timedelta

from booking_app import repositories
from booking_app.models import BookingFilters, BookingInput, BookingUpdate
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


# ------------------------------------ session attendees and capacity (T2-03)


def _session_place(connection, user, slot_id, day, booked_for=None):
    return booking_service.create_booking(
        connection, user,
        BookingInput(resource_id=1, booking_date=day, start_time="09:00", end_time="10:00",
                     reason="Help", booked_for_user_id=booked_for, slot_id=slot_id),
    )


def test_students_see_only_their_own_session_bookings(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday)
    mine = _session_place(app_db, users["student"], slot_id, future_weekday)
    made_for_them = _session_place(app_db, users["staff"], slot_id, future_weekday,
                                   booked_for=users["other_student"].user_id)
    _session_place(app_db, users["staff"], slot_id, future_weekday)
    _book(app_db, users["student"], future_weekday, "11:00")  # an individual booking, not in the session

    def seen_by(name):
        found = search_service.search_bookings(app_db, users[name], BookingFilters(slot_id=slot_id))
        return [booking.booking_id for booking in found]

    assert seen_by("student") == [mine.booking_id]
    assert seen_by("other_student") == [made_for_them.booking_id]
    assert len(seen_by("staff")) == len(seen_by("manager")) == 3


def test_session_capacity_excludes_cancelled_places(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday, max_attendees=2)
    first = _session_place(app_db, users["student"], slot_id, future_weekday)
    _session_place(app_db, users["other_student"], slot_id, future_weekday)
    assert reference_service.get_session_slot(app_db, slot_id).is_full

    booking_service.cancel_booking(app_db, users["student"], first.booking_id)

    slot = reference_service.get_session_slot(app_db, slot_id)
    assert (slot.seats_taken, slot.seats_left, slot.is_full) == (1, 1, False)
    _session_place(app_db, users["staff"], slot_id, future_weekday)  # the freed seat can be taken
    assert reference_service.get_session_slot(app_db, slot_id).is_full


def test_attended_and_no_show_places_still_take_a_seat(app_db, users):
    past = date.today() - timedelta(days=7)
    slot_id = make_slot(app_db, past, max_attendees=3)
    ids = [
        repositories.insert_booking(
            app_db, user_id=user_id, resource_id=1, booking_date=past.isoformat(),
            start_time="09:00", end_time="10:00", reason="Help", slot_id=slot_id,
        )
        for user_id in (1, 2, 3)
    ]
    app_db.commit()

    booking_service.update_booking(app_db, users["staff"], ids[0], BookingUpdate(status="Attended"))
    booking_service.update_booking(app_db, users["staff"], ids[1], BookingUpdate(status="No-show"))
    booking_service.cancel_booking(app_db, users["staff"], ids[2])

    slot = reference_service.get_session_slot(app_db, slot_id)
    assert (slot.seats_taken, slot.seats_left) == (2, 1)
