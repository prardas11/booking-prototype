from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from booking_app import repositories
from booking_app.auth import PermissionDenied
from booking_app.models import BookingInput, BookingUpdate
from booking_app.services import booking_service
from booking_app.services.booking_service import BookingError
from booking_app.validation import ValidationError
from conftest import booking_input as _input, make_slot, next_weekday


def _audit_actions(connection):
    return [row["action"] for row in repositories.fetch_audit_rows(connection)]


def _insert_past_booking(connection, user_id=1, resource_id=1):
    past = date.today() - timedelta(days=14)
    booking_id = repositories.insert_booking(
        connection, user_id=user_id, resource_id=resource_id,
        booking_date=past.isoformat(), start_time="10:00", end_time="11:00", reason="Old",
    )
    connection.commit()
    return booking_id


# ------------------------------------------------------------------ create


def test_student_creates_own_booking_and_it_is_audited(app_db, users, future_weekday):
    booking = booking_service.create_booking(app_db, users["student"], _input(future_weekday, reason="  Revision  "))
    assert booking.status == "Booked"
    assert booking.reason == "Revision"
    assert booking.user_id == users["student"].user_id
    assert booking.department == "Engineering"
    assert booking.course == "Engineering Design"
    assert _audit_actions(app_db) == ["CREATE"]


def test_manager_cannot_create(app_db, users, future_weekday):
    with pytest.raises(PermissionDenied):
        booking_service.create_booking(app_db, users["manager"], _input(future_weekday))


def test_only_staff_can_book_for_someone_else(app_db, users, future_weekday):
    with pytest.raises(PermissionDenied):
        booking_service.create_booking(
            app_db, users["student"], _input(future_weekday, booked_for_user_id=2)
        )
    booking = booking_service.create_booking(
        app_db, users["staff"], _input(future_weekday, booked_for_user_id=2)
    )
    assert booking.attendee_id == "STU000002"
    assert booking.department == "Arts and Humanities"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"day": date.today() - timedelta(days=1)},
        {"day": date.today() + timedelta(days=400)},
        {"start": "09:15", "end": "10:00"},
        {"start": "07:00", "end": "08:30"},
        {"start": "09:00", "end": "13:30"},
        {"reason": "   "},
    ],
)
def test_invalid_input_is_rejected_without_saving(app_db, users, future_weekday, kwargs):
    day = kwargs.pop("day", future_weekday)
    with pytest.raises(ValidationError) as error:
        booking_service.create_booking(app_db, users["student"], _input(day, **kwargs))
    assert error.value.messages
    assert app_db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 0


def test_weekend_rejected_for_weekday_only_resource(app_db, users):
    saturday = next_weekday(5)
    with pytest.raises(ValidationError, match="not open on weekends"):
        booking_service.create_booking(app_db, users["student"], _input(saturday, resource_id=2))
    # Resource 1 opens at weekends.
    booking_service.create_booking(app_db, users["student"], _input(saturday, resource_id=1))


# --------------------------------------------------------------- conflicts


def test_overlap_rejected_adjacent_allowed(app_db, users, future_weekday):
    booking_service.create_booking(app_db, users["student"], _input(future_weekday, "10:00", "11:00"))
    with pytest.raises(BookingError, match="already booked"):
        booking_service.create_booking(app_db, users["other_student"], _input(future_weekday, "10:30", "11:30"))
    booking_service.create_booking(app_db, users["other_student"], _input(future_weekday, "11:00", "12:00"))
    booking_service.create_booking(app_db, users["other_student"], _input(future_weekday, "09:00", "10:00"))


def test_cancelled_booking_frees_the_slot(app_db, users, future_weekday):
    first = booking_service.create_booking(app_db, users["student"], _input(future_weekday))
    booking_service.cancel_booking(app_db, users["student"], first.booking_id)
    booking_service.create_booking(app_db, users["other_student"], _input(future_weekday))


def test_update_does_not_conflict_with_itself(app_db, users, future_weekday):
    booking = booking_service.create_booking(app_db, users["student"], _input(future_weekday, "10:00", "11:00"))
    moved = booking_service.update_booking(
        app_db, users["student"], booking.booking_id,
        BookingUpdate(start_time="10:30", end_time="11:30"),
    )
    assert (moved.start_time, moved.end_time) == ("10:30", "11:30")
    assert _audit_actions(app_db) == ["CREATE", "UPDATE"]


def test_update_into_conflict_is_rejected(app_db, users, future_weekday):
    booking_service.create_booking(app_db, users["other_student"], _input(future_weekday, "12:00", "13:00"))
    mine = booking_service.create_booking(app_db, users["student"], _input(future_weekday, "10:00", "11:00"))
    with pytest.raises(BookingError, match="already booked"):
        booking_service.update_booking(
            app_db, users["student"], mine.booking_id,
            BookingUpdate(start_time="12:30", end_time="13:30"),
        )
    assert repositories.fetch_booking(app_db, mine.booking_id).start_time == "10:00"


@pytest.mark.parametrize("busy_resource, busy_start", [(2, "10:00"), (1, "14:00")])
def test_move_resource_and_time_together(app_db, users, future_weekday, busy_resource, busy_start):
    # One in-between state clashes (new resource at the old time, or old resource
    # at the new time); the final state does not, so the move succeeds.
    end = f"{int(busy_start[:2]) + 1:02d}:00"
    booking_service.create_booking(app_db, users["other_student"],
                                   _input(future_weekday, busy_start, end, resource_id=busy_resource))
    mine = booking_service.create_booking(app_db, users["student"], _input(future_weekday, "10:00", "11:00", resource_id=1))
    moved = booking_service.update_booking(
        app_db, users["student"], mine.booking_id,
        BookingUpdate(resource_id=2, start_time="14:00", end_time="15:00"),
    )
    assert (moved.resource_id, moved.start_time) == (2, "14:00")


def test_move_blocked_both_ways_is_rolled_back_with_clear_message(app_db, users, future_weekday):
    booking_service.create_booking(app_db, users["other_student"], _input(future_weekday, "14:00", "15:00", resource_id=1))
    booking_service.create_booking(app_db, users["other_student"], _input(future_weekday, "10:00", "11:00", resource_id=2))
    mine = booking_service.create_booking(app_db, users["student"], _input(future_weekday, "10:00", "11:00", resource_id=1))
    with pytest.raises(BookingError, match="Cancel it and create"):
        booking_service.update_booking(
            app_db, users["student"], mine.booking_id,
            BookingUpdate(resource_id=2, start_time="14:00", end_time="15:00"),
        )
    unchanged = repositories.fetch_booking(app_db, mine.booking_id)
    assert (unchanged.resource_id, unchanged.start_time) == (1, "10:00")
    assert _audit_actions(app_db).count("UPDATE") == 0


# ------------------------------------------------------ ownership and roles


def test_student_cannot_see_or_change_another_students_booking(app_db, users, future_weekday):
    theirs = booking_service.create_booking(app_db, users["other_student"], _input(future_weekday))
    with pytest.raises(BookingError, match="not found"):
        booking_service.cancel_booking(app_db, users["student"], theirs.booking_id)
    with pytest.raises(BookingError, match="not found"):
        booking_service.update_booking(app_db, users["student"], theirs.booking_id, BookingUpdate(reason="x"))


def test_staff_can_cancel_any_booking_manager_cannot(app_db, users, future_weekday):
    booking = booking_service.create_booking(app_db, users["student"], _input(future_weekday))
    with pytest.raises(PermissionDenied):
        booking_service.cancel_booking(app_db, users["manager"], booking.booking_id)
    cancelled = booking_service.cancel_booking(app_db, users["staff"], booking.booking_id)
    assert cancelled.status == "Cancelled"
    with pytest.raises(BookingError, match="Only Booked"):
        booking_service.cancel_booking(app_db, users["staff"], booking.booking_id)


def test_delete_requires_staff_and_cancelled_and_keeps_audit(app_db, users, future_weekday):
    booking = booking_service.create_booking(app_db, users["student"], _input(future_weekday))
    with pytest.raises(BookingError, match="Cancel it first"):
        booking_service.delete_booking(app_db, users["staff"], booking.booking_id)
    booking_service.cancel_booking(app_db, users["student"], booking.booking_id)
    with pytest.raises(PermissionDenied):
        booking_service.delete_booking(app_db, users["student"], booking.booking_id)
    booking_service.delete_booking(app_db, users["staff"], booking.booking_id)

    assert repositories.fetch_booking(app_db, booking.booking_id) is None
    rows = repositories.fetch_audit_rows(app_db)
    assert [r["action"] for r in rows] == ["CREATE", "CANCEL", "DELETE"]
    assert f"Deleted booking {booking.booking_id}" in rows[-1]["change_summary"]


# --------------------------------------------------- status and history


def test_attendance_only_by_staff_and_not_in_future(app_db, users, future_weekday):
    upcoming = booking_service.create_booking(app_db, users["student"], _input(future_weekday))
    with pytest.raises(ValidationError, match="on or after the booking date"):
        booking_service.update_booking(app_db, users["staff"], upcoming.booking_id, BookingUpdate(status="Attended"))

    past_id = _insert_past_booking(app_db)
    with pytest.raises(PermissionDenied):
        booking_service.update_booking(app_db, users["student"], past_id, BookingUpdate(status="Attended"))
    attended = booking_service.update_booking(app_db, users["staff"], past_id, BookingUpdate(status="No-show"))
    assert attended.status == "No-show"
    with pytest.raises(ValidationError, match="final"):
        booking_service.update_booking(app_db, users["staff"], past_id, BookingUpdate(status="Attended"))


def test_historical_booking_reason_can_change_but_date_cannot_move_to_past(app_db, users):
    past_id = _insert_past_booking(app_db)
    updated = booking_service.update_booking(app_db, users["student"], past_id, BookingUpdate(reason="Notes"))
    assert updated.reason == "Notes"
    with pytest.raises(ValidationError):
        booking_service.update_booking(
            app_db, users["student"], past_id,
            BookingUpdate(booking_date=date.today() - timedelta(days=3)),
        )


# ------------------------------------------------- session slots (T2-01)


def _place(connection, user, slot_id, day, start="09:00", end="10:00", **extra):
    """Book a place in a session slot on resource 1 (BR-31 to BR-36)."""
    return booking_service.create_booking(
        connection,
        user,
        _input(day, start, end, slot_id=slot_id, reason="Support session", **extra),
    )


def _row_counts(connection):
    return {
        table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("bookings", "booking_resource", "audit_log")
    }


def test_session_place_records_its_slot_and_is_audited(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday)
    booking = _place(app_db, users["student"], slot_id, future_weekday)

    assert booking.slot_id == slot_id
    assert (booking.resource_id, booking.booking_date, booking.start_time, booking.end_time) == (
        1, future_weekday.isoformat(), "09:00", "10:00",
    )
    rows = repositories.fetch_audit_rows(app_db)
    assert [row["action"] for row in rows] == ["CREATE"]
    assert f"slot {slot_id}" in rows[0]["change_summary"]


def test_booking_input_for_a_slot_copies_the_timetable(app_db, future_weekday):
    slot_id = make_slot(app_db, future_weekday, "13:00", "14:00")
    slot = repositories.fetch_session_slot(app_db, slot_id)

    data = BookingInput.for_slot(slot, reason="Drop-in")

    assert (data.slot_id, data.resource_id, data.booking_date, data.start_time, data.end_time) == (
        slot_id, 1, future_weekday, "13:00", "14:00",
    )


def test_several_people_share_one_session_without_conflicting(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday, max_attendees=3)
    for name in ("student", "other_student", "staff"):
        _place(app_db, users[name], slot_id, future_weekday)

    slot = repositories.fetch_session_slot(app_db, slot_id)
    assert (slot.seats_taken, slot.seats_left, slot.is_full) == (3, 0, True)


@pytest.mark.parametrize(
    "override",
    [
        {"start": "09:30", "end": "10:30"},
        {"resource_id": 2},
        {"day_offset": 1},
    ],
)
def test_slot_date_resource_and_times_cannot_be_overridden(app_db, users, future_weekday, override):
    slot_id = make_slot(app_db, future_weekday)
    day = future_weekday + timedelta(days=override.pop("day_offset", 0))
    times = {"start": "09:00", "end": "10:00", **override}

    with pytest.raises(BookingError, match="session's resource, date and times"):
        booking_service.create_booking(
            app_db, users["student"], _input(day, slot_id=slot_id, reason="Help", **times)
        )
    assert _row_counts(app_db)["bookings"] == 0


def test_session_place_cannot_be_rescheduled_by_an_update(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday)
    booking = _place(app_db, users["student"], slot_id, future_weekday)

    with pytest.raises(ValidationError, match="timetabled session"):
        booking_service.update_booking(
            app_db, users["student"], booking.booking_id,
            BookingUpdate(start_time="10:00", end_time="11:00"),
        )
    assert repositories.fetch_booking(app_db, booking.booking_id).start_time == "09:00"


def test_full_session_is_rejected_with_a_clear_message(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday, max_attendees=1)
    _place(app_db, users["student"], slot_id, future_weekday)

    with pytest.raises(BookingError, match="That session is full"):
        _place(app_db, users["other_student"], slot_id, future_weekday)
    assert _row_counts(app_db) == {"bookings": 1, "booking_resource": 1, "audit_log": 1}


def test_a_person_cannot_hold_two_places_in_one_session(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday)
    _place(app_db, users["student"], slot_id, future_weekday)

    with pytest.raises(BookingError, match="You already have a place in this session"):
        _place(app_db, users["student"], slot_id, future_weekday)
    with pytest.raises(BookingError, match="Synthetic Student 001 already has a place"):
        _place(app_db, users["staff"], slot_id, future_weekday,
               booked_for_user_id=users["student"].user_id)
    assert _row_counts(app_db)["bookings"] == 1


def test_staff_can_book_a_student_into_a_session(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday)
    booking = _place(app_db, users["staff"], slot_id, future_weekday,
                     booked_for_user_id=users["other_student"].user_id)

    assert booking.user_id == users["staff"].user_id
    assert booking.attendee_id == "STU000002"
    assert booking.slot_id == slot_id


def test_course_booked_session_has_no_free_places(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday)
    course_booking = app_db.execute(
        """
        INSERT INTO bookings (user_id, booking_date, start_time, end_time,
                              booking_status_id, course_id, slot_id)
        VALUES (3, ?, '09:00', '10:00', 1, 1, ?)
        """,
        (future_weekday.isoformat(), slot_id),
    ).lastrowid
    app_db.execute("INSERT INTO booking_resource VALUES (?, 1, 1)", (course_booking,))
    app_db.commit()

    with pytest.raises(BookingError, match="whole course"):
        _place(app_db, users["student"], slot_id, future_weekday)


def test_unknown_session_is_rejected(app_db, users, future_weekday):
    with pytest.raises(ValidationError, match="Choose a session from the list"):
        _place(app_db, users["student"], 999, future_weekday)


def test_session_that_has_started_cannot_be_booked(app_db, users):
    now = datetime(2030, 6, 5, 9, 15)  # a Wednesday, during the 09:00 session
    slot_id = make_slot(app_db, now.date())

    with pytest.raises(ValidationError, match="already started"):
        booking_service.create_booking(
            app_db, users["student"],
            _input(now.date(), "09:00", "10:00", slot_id=slot_id, reason="Help"),
            now=now,
        )


def test_session_place_and_its_audit_row_are_written_together(app_db, users, future_weekday, monkeypatch):
    slot_id = make_slot(app_db, future_weekday)

    def broken_audit(*args, **kwargs):
        raise RuntimeError("audit store unavailable")

    monkeypatch.setattr(repositories, "insert_audit", broken_audit)
    with pytest.raises(RuntimeError, match="audit store unavailable"):
        _place(app_db, users["student"], slot_id, future_weekday)
    assert _row_counts(app_db) == {"bookings": 0, "booking_resource": 0, "audit_log": 0}


# ------------------------- failed slot writes leave nothing behind (T2-04)
#
# Each test makes the service's own checks pass on stale data, so the write
# reaches the database and is stopped by a trigger part-way through. The
# transaction must roll back every row it had written.


def _stale(monkeypatch, connection, slot_id, **changes):
    """Make the service see the slot as it was before, changed by ``changes``."""
    stale = replace(repositories.fetch_session_slot(connection, slot_id), **changes)
    monkeypatch.setattr(repositories, "fetch_session_slot", lambda *args, **kwargs: stale)


def test_database_full_check_leaves_no_partial_booking_or_audit(app_db, users, future_weekday, monkeypatch):
    slot_id = make_slot(app_db, future_weekday, max_attendees=1)
    _place(app_db, users["student"], slot_id, future_weekday)
    _stale(monkeypatch, app_db, slot_id, seats_taken=0)  # another user took the last seat

    with pytest.raises(BookingError, match="That session is full"):
        _place(app_db, users["other_student"], slot_id, future_weekday)
    assert _row_counts(app_db) == {"bookings": 1, "booking_resource": 1, "audit_log": 1}


def test_database_duplicate_check_leaves_no_partial_booking_or_audit(app_db, users, future_weekday, monkeypatch):
    slot_id = make_slot(app_db, future_weekday)
    _place(app_db, users["student"], slot_id, future_weekday)
    monkeypatch.setattr(repositories, "has_active_slot_place", lambda *args, **kwargs: False)

    with pytest.raises(BookingError, match="already has a place in this session"):
        _place(app_db, users["student"], slot_id, future_weekday)
    assert _row_counts(app_db) == {"bookings": 1, "booking_resource": 1, "audit_log": 1}


def test_failure_after_the_booking_row_is_written_rolls_that_row_back(app_db, users, future_weekday, monkeypatch):
    # The service believes the slot is on resource 2, so it writes the bookings
    # row; the booking_resource row then breaks BR-32 and the trigger aborts.
    slot_id = make_slot(app_db, future_weekday, resource_id=1)
    _stale(monkeypatch, app_db, slot_id, resource_id=2)

    with pytest.raises(BookingError, match="session's resource, date and times"):
        booking_service.create_booking(
            app_db, users["student"],
            _input(future_weekday, "09:00", "10:00", resource_id=2, slot_id=slot_id, reason="Help"),
        )
    assert _row_counts(app_db) == {"bookings": 0, "booking_resource": 0, "audit_log": 0}


def test_failed_cancel_of_a_session_place_keeps_the_seat_and_audit_unchanged(app_db, users, future_weekday, monkeypatch):
    slot_id = make_slot(app_db, future_weekday, max_attendees=1)
    booking = _place(app_db, users["student"], slot_id, future_weekday)

    def broken_audit(*args, **kwargs):
        raise RuntimeError("audit store unavailable")

    monkeypatch.setattr(repositories, "insert_audit", broken_audit)
    with pytest.raises(RuntimeError):
        booking_service.cancel_booking(app_db, users["student"], booking.booking_id)

    assert repositories.fetch_booking(app_db, booking.booking_id).status == "Booked"
    assert repositories.fetch_session_slot(app_db, slot_id).is_full
    assert _audit_actions(app_db) == ["CREATE"]


def test_person_with_a_place_in_a_full_session_is_told_they_have_one(app_db, users, future_weekday):
    slot_id = make_slot(app_db, future_weekday, max_attendees=1)
    _place(app_db, users["student"], slot_id, future_weekday)

    with pytest.raises(BookingError, match="You already have a place in this session"):
        _place(app_db, users["student"], slot_id, future_weekday)
