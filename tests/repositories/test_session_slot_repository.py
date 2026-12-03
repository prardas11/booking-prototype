"""SessionSlotRepository: slot reads with active seat counts (BR-31, BR-33, BR-35)."""

import itertools
from datetime import date, timedelta

from conftest import make_slot
from repositories.booking_repository import BookingRepository

_CODES = itertools.count(500000)


def _repository(connection):
    from repositories.session_slot_repository import SessionSlotRepository

    return SessionSlotRepository(connection)


def _place(connection, slot_id, day, user_id, status="Booked"):
    bookings = BookingRepository(connection)
    booking_id = bookings.insert_booking(
        user_id=user_id, resource_id=1, booking_date=day.isoformat(),
        start_time="09:00", end_time="10:00", reason="Help", slot_id=slot_id,
        booking_code=f"{next(_CODES):06d}",
    )
    if status != "Booked":
        bookings.update_booking_fields(booking_id, status=status)
    connection.commit()
    return booking_id


def test_seat_count_leaves_out_cancelled_places(app_db):
    past = date.today() - timedelta(days=7)
    slot_id = make_slot(app_db, past, max_attendees=4)
    _place(app_db, slot_id, past, 1, "Attended")
    _place(app_db, slot_id, past, 2, "No-show")
    _place(app_db, slot_id, past, 3, "Cancelled")

    slot = _repository(app_db).fetch_session_slot(slot_id)

    assert (slot.resource_name, slot.max_attendees, slot.seats_taken, slot.seats_left) == (
        "Study Room 1", 4, 2, 2,
    )
    assert not slot.course_booked and not slot.is_full


def test_active_place_lookup_counts_the_attendee_not_the_booker(app_db):
    day = date.today() + timedelta(days=7)
    slot_id = make_slot(app_db, day)
    booking_id = BookingRepository(app_db).insert_booking(
        user_id=3, resource_id=1, booking_date=day.isoformat(), start_time="09:00",
        end_time="10:00", reason="Help", booked_for_user_id=2, slot_id=slot_id,
        booking_code="409999",
    )
    app_db.commit()
    repository = _repository(app_db)

    assert repository.has_active_slot_place(slot_id, 2)
    assert not repository.has_active_slot_place(slot_id, 3)
    BookingRepository(app_db).update_booking_fields(booking_id, status="Cancelled")
    app_db.commit()
    assert not repository.has_active_slot_place(slot_id, 2)


def test_unknown_slot_is_none(app_db):
    assert _repository(app_db).fetch_session_slot(999) is None
