"""No two active bookings may hold the same resource at overlapping times."""

import sqlite3
from datetime import datetime

import pytest
from features.bookings.booking_validator import BookingValidator
from repositories.database import Database

from conftest import booking_input as _input
from features.bookings.booking_service import BookingService
from features.suggestions.availability_finder import AvailabilityFinder
from models.errors import BookingError
from repositories.booking_repository import BookingRepository


def _count(connection):
    return connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]


@pytest.mark.parametrize(
    "start, end",
    [
        ("10:00", "11:00"),
        ("09:30", "10:30"),
        ("10:30", "11:30"),
        ("09:00", "12:00"),
        ("10:00", "10:30"),
    ],
)
def test_every_kind_of_overlap_is_rejected(app_db, users, future_weekday, start, end):
    BookingService(app_db).create_booking(
        users["student"], _input(future_weekday, "10:00", "11:00")
    )
    with pytest.raises(BookingError, match="already booked"):
        BookingService(app_db).create_booking(
            users["other_student"], _input(future_weekday, start, end)
        )
    assert _count(app_db) == 1


def test_same_time_on_a_different_resource_is_fine(app_db, users, future_weekday):
    BookingService(app_db).create_booking(
        users["student"], _input(future_weekday, "10:00", "11:00", 1)
    )
    BookingService(app_db).create_booking(
        users["other_student"], _input(future_weekday, "10:00", "11:00", 2)
    )
    assert _count(app_db) == 2


def test_database_blocks_conflict_if_service_check_is_raced(
    app_db, users, future_weekday, monkeypatch
):
    """Simulate another user booking between our check and our write."""
    BookingService(app_db).create_booking(
        users["student"], _input(future_weekday, "10:00", "11:00")
    )
    monkeypatch.setattr(BookingRepository, "find_conflicts", lambda *a, **k: [])
    with pytest.raises(BookingError, match="already booked"):
        BookingService(app_db).create_booking(
            users["other_student"], _input(future_weekday, "10:30", "11:30")
        )
    assert _count(app_db) == 1
    assert [r["action"] for r in BookingRepository(app_db).fetch_audit_rows()] == ["CREATE"]


def test_two_connections_cannot_double_book(tmp_path, app_db, users, future_weekday, monkeypatch):
    """Two app sessions on the same database file both try to take 10:00-11:00."""
    db = tmp_path / "shared.sqlite3"
    disk = sqlite3.connect(db)
    app_db.backup(disk)
    disk.close()
    first, second = Database(db).connect(), Database(db).connect()
    try:
        monkeypatch.setattr(BookingRepository, "find_conflicts", lambda *a, **k: [])
        BookingService(first).create_booking(
            users["student"], _input(future_weekday, "10:00", "11:00")
        )
        with pytest.raises(BookingError):
            BookingService(second).create_booking(
                users["other_student"], _input(future_weekday, "10:00", "11:00")
            )
        assert _count(second) == 1
    finally:
        first.close()
        second.close()


def test_adhoc_booking_cannot_overlap_a_timetabled_session(app_db, users, future_weekday):
    slot_id = app_db.execute(
        "INSERT INTO session_slot (resource_id, session_date, start_time, end_time, max_attendees) "
        "VALUES (1, ?, '09:00', '10:00', 10)",
        (future_weekday.isoformat(),),
    ).lastrowid
    booking_id = app_db.execute(
        "INSERT INTO bookings (user_id, booking_date, start_time, end_time, booking_status_id, slot_id, booking_code) "
        "VALUES (2, ?, '09:00', '10:00', 1, ?, '200001')",
        (future_weekday.isoformat(), slot_id),
    ).lastrowid
    app_db.execute("INSERT INTO booking_resource VALUES (?, 1, 1)", (booking_id,))
    app_db.commit()
    with pytest.raises(BookingError, match="already booked"):
        BookingService(app_db).create_booking(
            users["student"], _input(future_weekday, "09:30", "10:30")
        )


def test_busy_intervals_merge_and_hide_cancelled(app_db, users, future_weekday):
    BookingService(app_db).create_booking(
        users["student"], _input(future_weekday, "10:00", "11:00")
    )
    BookingService(app_db).create_booking(
        users["student"], _input(future_weekday, "11:00", "12:00")
    )
    gone = BookingService(app_db).create_booking(
        users["student"], _input(future_weekday, "15:00", "16:00")
    )
    BookingService(app_db).cancel_booking(users["student"], gone.booking_id)
    assert AvailabilityFinder(app_db).busy_intervals(1, future_weekday) == [("10:00", "12:00")]
    assert AvailabilityFinder(app_db).busy_intervals(2, future_weekday) == []


def test_booking_a_time_that_has_passed_today_is_rejected(app_db, users):
    now = datetime(2030, 6, 5, 11, 20)  # a Wednesday
    with pytest.raises(Exception, match="already passed"):
        BookingService(app_db).create_booking(
            users["student"], _input(now.date(), "11:00", "12:00"), now=now
        )
    booking = BookingService(app_db).create_booking(
        users["student"], _input(now.date(), "11:30", "12:30"), now=now
    )
    assert booking.start_time == "11:30"


# ------------------------------------------------------ availability helpers


def test_free_times_skip_booked_periods():
    busy = [("10:00", "11:00"), ("13:00", "14:30")]
    starts = AvailabilityFinder.free_start_times(busy)
    assert "09:30" in starts and "10:00" not in starts and "10:30" not in starts
    assert "11:00" in starts and "14:00" not in starts and "14:30" in starts
    assert starts[-1] == "19:30"
    assert AvailabilityFinder.free_start_times(busy, earliest="12:00")[0] == "12:00"
    # Ends stop at the next booking, at 4 hours, and at closing time.
    assert AvailabilityFinder.free_end_times("09:00", busy) == ["09:30", "10:00"]
    assert AvailabilityFinder.free_end_times("11:00", busy) == ["11:30", "12:00", "12:30", "13:00"]
    assert AvailabilityFinder.free_end_times("15:00", busy)[-1] == "19:00"
    assert AvailabilityFinder.free_end_times("18:30", [])[-1] == "20:00"


def test_merge_intervals():
    assert AvailabilityFinder.merge_intervals(
        [("11:00", "12:00"), ("09:00", "10:00"), ("09:30", "11:00")]
    ) == [("09:00", "12:00")]


def test_past_time_and_id_format():
    now = datetime(2030, 6, 5, 11, 20)
    assert BookingValidator.past_time_errors(now.date(), "11:00", now)
    assert BookingValidator.past_time_errors(now.date(), "11:30", now) == []
    assert BookingValidator.institutional_id_error("stu000001") is None
    assert BookingValidator.institutional_id_error("STU12345")
    assert BookingValidator.institutional_id_error("ABC000001")


# --------------------------------------------- session slots (T2-04)


def _place(connection, user, slot_id, day, start="09:00", end="10:00"):
    return BookingService(connection).create_booking(
        user, _input(day, start, end, slot_id=slot_id, reason="Support session")
    )


def test_attendees_of_one_session_do_not_conflict_with_each_other(app_db, users, future_weekday):
    from conftest import make_slot

    slot_id = make_slot(app_db, future_weekday, max_attendees=5)
    for name in ("student", "other_student", "staff"):
        _place(app_db, users[name], slot_id, future_weekday)

    assert _count(app_db) == 3
    assert AvailabilityFinder(app_db).busy_intervals(1, future_weekday) == [("09:00", "10:00")]


def test_session_place_clashes_with_an_overlapping_individual_booking(
    app_db, users, future_weekday
):
    # BR-34: only places in the same slot are exempt from the overlap rule.
    from conftest import make_slot

    BookingService(app_db).create_booking(
        users["other_student"], _input(future_weekday, "09:30", "10:30")
    )
    slot_id = make_slot(app_db, future_weekday)

    with pytest.raises(BookingError, match="already booked"):
        _place(app_db, users["student"], slot_id, future_weekday)
    assert _count(app_db) == 1


def test_places_in_different_sessions_at_the_same_time_still_conflict(
    app_db, users, future_weekday
):
    from conftest import make_slot

    first = make_slot(app_db, future_weekday, "09:00", "10:00")
    second = make_slot(app_db, future_weekday, "09:30", "10:30")
    _place(app_db, users["student"], first, future_weekday)

    with pytest.raises(BookingError, match="already booked"):
        _place(app_db, users["other_student"], second, future_weekday, "09:30", "10:30")
    assert _count(app_db) == 1


def test_two_connections_cannot_both_take_the_last_seat(
    tmp_path, app_db, users, future_weekday, monkeypatch
):
    """Two app sessions both see one free seat; the database lets only one take it."""
    from conftest import make_slot
    from repositories.session_slot_repository import SessionSlotRepository

    slot_id = make_slot(app_db, future_weekday, max_attendees=1)
    db = tmp_path / "shared-seat.sqlite3"
    disk = sqlite3.connect(db)
    app_db.backup(disk)
    disk.close()
    first, second = Database(db).connect(), Database(db).connect()
    try:
        seen_before = SessionSlotRepository(second).fetch_session_slot(slot_id)  # one seat free
        _place(first, users["student"], slot_id, future_weekday)
        monkeypatch.setattr(
            SessionSlotRepository, "fetch_session_slot", lambda self, sid: seen_before
        )

        with pytest.raises(BookingError, match="That session is full"):
            _place(second, users["other_student"], slot_id, future_weekday)
        assert _count(second) == 1
        assert [r["action"] for r in BookingRepository(second).fetch_audit_rows()] == ["CREATE"]
    finally:
        first.close()
        second.close()
