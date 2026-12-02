from datetime import date, timedelta

import pytest

from conftest import booking_input as _input, next_weekday
from features.bookings.booking_service import BookingService
from models.booking_requests import BookingUpdate
from models.errors import BookingError, PermissionDenied, ValidationError
from repositories.booking_repository import BookingRepository


def _audit_actions(connection):
    return [row["action"] for row in BookingRepository(connection).fetch_audit_rows()]


def _insert_past_booking(connection, user_id=1, resource_id=1):
    past = date.today() - timedelta(days=14)
    booking_id = BookingRepository(connection).insert_booking(
        user_id=user_id,
        resource_id=resource_id,
        booking_date=past.isoformat(),
        start_time="10:00",
        end_time="11:00",
        reason="Old",
        booking_code="100001",
    )
    connection.commit()
    return booking_id


# ------------------------------------------------------------------ create


def test_student_creates_own_booking_and_it_is_audited(app_db, users, future_weekday):
    booking = BookingService(app_db).create_booking(
        users["student"], _input(future_weekday, reason="  Revision  ")
    )
    assert booking.status == "Booked"
    assert booking.reason == "Revision"
    assert booking.user_id == users["student"].user_id
    assert booking.department == "Engineering"
    assert booking.course == "Engineering Design"
    assert _audit_actions(app_db) == ["CREATE"]


def test_manager_cannot_create(app_db, users, future_weekday):
    with pytest.raises(PermissionDenied):
        BookingService(app_db).create_booking(users["manager"], _input(future_weekday))


def test_only_staff_can_book_for_someone_else(app_db, users, future_weekday):
    with pytest.raises(PermissionDenied):
        BookingService(app_db).create_booking(
            users["student"], _input(future_weekday, booked_for_user_id=2)
        )
    booking = BookingService(app_db).create_booking(
        users["staff"], _input(future_weekday, booked_for_user_id=2)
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
        BookingService(app_db).create_booking(users["student"], _input(day, **kwargs))
    assert error.value.messages
    assert app_db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 0


def test_weekend_rejected_for_weekday_only_resource(app_db, users):
    saturday = next_weekday(5)
    with pytest.raises(ValidationError, match="not open on weekends"):
        BookingService(app_db).create_booking(users["student"], _input(saturday, resource_id=2))
    # Resource 1 opens at weekends.
    BookingService(app_db).create_booking(users["student"], _input(saturday, resource_id=1))


# --------------------------------------------------------------- conflicts


def test_overlap_rejected_adjacent_allowed(app_db, users, future_weekday):
    BookingService(app_db).create_booking(
        users["student"], _input(future_weekday, "10:00", "11:00")
    )
    with pytest.raises(BookingError, match="already booked"):
        BookingService(app_db).create_booking(
            users["other_student"], _input(future_weekday, "10:30", "11:30")
        )
    BookingService(app_db).create_booking(
        users["other_student"], _input(future_weekday, "11:00", "12:00")
    )
    BookingService(app_db).create_booking(
        users["other_student"], _input(future_weekday, "09:00", "10:00")
    )


def test_cancelled_booking_frees_the_slot(app_db, users, future_weekday):
    first = BookingService(app_db).create_booking(users["student"], _input(future_weekday))
    BookingService(app_db).cancel_booking(users["student"], first.booking_id)
    BookingService(app_db).create_booking(users["other_student"], _input(future_weekday))


def test_update_does_not_conflict_with_itself(app_db, users, future_weekday):
    booking = BookingService(app_db).create_booking(
        users["student"], _input(future_weekday, "10:00", "11:00")
    )
    moved = BookingService(app_db).update_booking(
        users["student"],
        booking.booking_id,
        BookingUpdate(start_time="10:30", end_time="11:30"),
    )
    assert (moved.start_time, moved.end_time) == ("10:30", "11:30")
    assert _audit_actions(app_db) == ["CREATE", "UPDATE"]


def test_update_into_conflict_is_rejected(app_db, users, future_weekday):
    BookingService(app_db).create_booking(
        users["other_student"], _input(future_weekday, "12:00", "13:00")
    )
    mine = BookingService(app_db).create_booking(
        users["student"], _input(future_weekday, "10:00", "11:00")
    )
    with pytest.raises(BookingError, match="already booked"):
        BookingService(app_db).update_booking(
            users["student"],
            mine.booking_id,
            BookingUpdate(start_time="12:30", end_time="13:30"),
        )
    assert BookingRepository(app_db).fetch_booking(mine.booking_id).start_time == "10:00"


@pytest.mark.parametrize("busy_resource, busy_start", [(2, "10:00"), (1, "14:00")])
def test_move_resource_and_time_together(app_db, users, future_weekday, busy_resource, busy_start):
    # One in-between state clashes (new resource at the old time, or old resource
    # at the new time); the final state does not, so the move succeeds.
    end = f"{int(busy_start[:2]) + 1:02d}:00"
    BookingService(app_db).create_booking(
        users["other_student"], _input(future_weekday, busy_start, end, resource_id=busy_resource)
    )
    mine = BookingService(app_db).create_booking(
        users["student"], _input(future_weekday, "10:00", "11:00", resource_id=1)
    )
    moved = BookingService(app_db).update_booking(
        users["student"],
        mine.booking_id,
        BookingUpdate(resource_id=2, start_time="14:00", end_time="15:00"),
    )
    assert (moved.resource_id, moved.start_time) == (2, "14:00")


def test_move_blocked_both_ways_is_rolled_back_with_clear_message(app_db, users, future_weekday):
    BookingService(app_db).create_booking(
        users["other_student"], _input(future_weekday, "14:00", "15:00", resource_id=1)
    )
    BookingService(app_db).create_booking(
        users["other_student"], _input(future_weekday, "10:00", "11:00", resource_id=2)
    )
    mine = BookingService(app_db).create_booking(
        users["student"], _input(future_weekday, "10:00", "11:00", resource_id=1)
    )
    with pytest.raises(BookingError, match="Cancel it and create"):
        BookingService(app_db).update_booking(
            users["student"],
            mine.booking_id,
            BookingUpdate(resource_id=2, start_time="14:00", end_time="15:00"),
        )
    unchanged = BookingRepository(app_db).fetch_booking(mine.booking_id)
    assert (unchanged.resource_id, unchanged.start_time) == (1, "10:00")
    assert _audit_actions(app_db).count("UPDATE") == 0


# ------------------------------------------------------ ownership and roles


def test_student_cannot_see_or_change_another_students_booking(app_db, users, future_weekday):
    theirs = BookingService(app_db).create_booking(users["other_student"], _input(future_weekday))
    with pytest.raises(BookingError, match="not found"):
        BookingService(app_db).cancel_booking(users["student"], theirs.booking_id)
    with pytest.raises(BookingError, match="not found"):
        BookingService(app_db).update_booking(
            users["student"], theirs.booking_id, BookingUpdate(reason="x")
        )


def test_staff_can_cancel_any_booking_manager_cannot(app_db, users, future_weekday):
    booking = BookingService(app_db).create_booking(users["student"], _input(future_weekday))
    with pytest.raises(PermissionDenied):
        BookingService(app_db).cancel_booking(users["manager"], booking.booking_id)
    cancelled = BookingService(app_db).cancel_booking(users["staff"], booking.booking_id)
    assert cancelled.status == "Cancelled"
    with pytest.raises(BookingError, match="Only Booked"):
        BookingService(app_db).cancel_booking(users["staff"], booking.booking_id)


def test_delete_requires_staff_and_cancelled_and_keeps_audit(app_db, users, future_weekday):
    booking = BookingService(app_db).create_booking(users["student"], _input(future_weekday))
    with pytest.raises(BookingError, match="Cancel it first"):
        BookingService(app_db).delete_booking(users["staff"], booking.booking_id)
    BookingService(app_db).cancel_booking(users["student"], booking.booking_id)
    with pytest.raises(PermissionDenied):
        BookingService(app_db).delete_booking(users["student"], booking.booking_id)
    BookingService(app_db).delete_booking(users["staff"], booking.booking_id)

    assert BookingRepository(app_db).fetch_booking(booking.booking_id) is None
    rows = BookingRepository(app_db).fetch_audit_rows()
    assert [r["action"] for r in rows] == ["CREATE", "CANCEL", "DELETE"]
    assert f"Deleted booking {booking.booking_id}" in rows[-1]["change_summary"]


# --------------------------------------------------- status and history


def test_attendance_only_by_staff_and_not_in_future(app_db, users, future_weekday):
    upcoming = BookingService(app_db).create_booking(users["student"], _input(future_weekday))
    with pytest.raises(ValidationError, match="on or after the booking date"):
        BookingService(app_db).update_booking(
            users["staff"], upcoming.booking_id, BookingUpdate(status="Attended")
        )

    past_id = _insert_past_booking(app_db)
    with pytest.raises(PermissionDenied):
        BookingService(app_db).update_booking(
            users["student"], past_id, BookingUpdate(status="Attended")
        )
    attended = BookingService(app_db).update_booking(
        users["staff"], past_id, BookingUpdate(status="No-show")
    )
    assert attended.status == "No-show"
    with pytest.raises(ValidationError, match="final"):
        BookingService(app_db).update_booking(
            users["staff"], past_id, BookingUpdate(status="Attended")
        )


def test_historical_booking_reason_can_change_but_date_cannot_move_to_past(app_db, users):
    past_id = _insert_past_booking(app_db)
    updated = BookingService(app_db).update_booking(
        users["student"], past_id, BookingUpdate(reason="Notes")
    )
    assert updated.reason == "Notes"
    with pytest.raises(ValidationError):
        BookingService(app_db).update_booking(
            users["student"],
            past_id,
            BookingUpdate(booking_date=date.today() - timedelta(days=3)),
        )


def test_create_booking_assigns_a_unique_six_digit_code(app_db, users, future_weekday):
    service = BookingService(app_db)
    first = service.create_booking(users["student"], _input(future_weekday, "10:00", "11:00"))
    second = service.create_booking(users["student"], _input(future_weekday, "12:00", "13:00"))

    for booking in (first, second):
        assert booking.booking_code is not None
        assert len(booking.booking_code) == 6 and booking.booking_code.isdigit()
    assert first.booking_code != second.booking_code
