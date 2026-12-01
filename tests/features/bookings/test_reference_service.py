"""ReferenceService: session slot listings for the booking form (T2-02)."""

from datetime import datetime, timedelta

from conftest import booking_input, make_slot
from features.bookings.booking_service import BookingService
from features.bookings.reference_service import ReferenceService


def test_upcoming_sessions_skip_past_and_already_started_ones(app_db):
    now = datetime(2030, 6, 5, 9, 15)  # a Wednesday, during the 09:00 session
    today = now.date()
    yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
    make_slot(app_db, yesterday, "13:00", "14:00")
    make_slot(app_db, today, "09:00", "10:00")
    later_today = make_slot(app_db, today, "13:00", "14:00")
    tomorrow_morning = make_slot(app_db, tomorrow, "09:00", "10:00")

    upcoming = ReferenceService(app_db).list_upcoming_session_slots(now=now)

    assert [slot.slot_id for slot in upcoming] == [later_today, tomorrow_morning]


def test_session_listing_shows_seats_left_without_attendee_details(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday, max_attendees=2)
    BookingService(app_db).create_booking(
        users["student"],
        booking_input(future_weekday, "09:00", "10:00", slot_id=slot_id, reason="Help"),
    )

    [slot] = ReferenceService(app_db).list_upcoming_session_slots()

    assert (slot.resource_name, slot.max_attendees, slot.seats_taken, slot.seats_left) == (
        "Study Room 1", 2, 1, 1,
    )
    assert ReferenceService(app_db).get_session_slot(slot_id) == slot
    shown = " ".join(str(value) for value in vars(slot).values())
    assert "STU000001" not in shown and "Synthetic Student" not in shown


def test_session_listing_can_be_limited_to_one_resource_or_date_range(app_db, future_weekday):
    make_slot(app_db, future_weekday, resource_id=1)
    on_lab = make_slot(app_db, future_weekday, resource_id=2)
    next_week = make_slot(app_db, future_weekday + timedelta(days=7), resource_id=1)
    reference = ReferenceService(app_db)

    assert [s.slot_id for s in reference.list_upcoming_session_slots(resource_id=2)] == [on_lab]
    assert [
        s.slot_id
        for s in reference.list_session_slots(start_date=future_weekday + timedelta(days=1))
    ] == [next_week]
    assert reference.get_session_slot(999) is None


# ------------------------------------ session attendees and capacity (T2-03)


def test_session_capacity_excludes_cancelled_places(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday, max_attendees=2)
    service = BookingService(app_db)

    def place(user):
        return service.create_booking(
            user, booking_input(future_weekday, "09:00", "10:00", slot_id=slot_id, reason="Help")
        )

    first = place(users["student"])
    place(users["other_student"])
    assert ReferenceService(app_db).get_session_slot(slot_id).is_full

    service.cancel_booking(users["student"], first.booking_id)

    slot = ReferenceService(app_db).get_session_slot(slot_id)
    assert (slot.seats_taken, slot.seats_left, slot.is_full) == (1, 1, False)
    place(users["staff"])  # the freed seat can be taken
    assert ReferenceService(app_db).get_session_slot(slot_id).is_full
