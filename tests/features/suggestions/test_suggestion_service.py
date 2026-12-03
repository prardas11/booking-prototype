from features.bookings.booking_service import BookingService
from features.bookings.reference_service import ReferenceService
from features.suggestions.suggestion_service import SuggestionService
from models.booking_requests import BookingFilters, BookingInput


def _book(connection, user, day, start, booked_for=None, resource_id=1):
    end = f"{int(start[:2]) + 1:02d}:00"
    return BookingService(connection).create_booking(
        user,
        BookingInput(
            resource_id=resource_id,
            booking_date=day,
            start_time=start,
            end_time=end,
            reason="Study",
            booked_for_user_id=booked_for,
        ),
    )


def test_students_only_see_their_own_bookings(app_db, users, future_weekday):
    mine = _book(app_db, users["student"], future_weekday, "09:00")
    for_me = _book(
        app_db, users["staff"], future_weekday, "10:00", booked_for=users["student"].user_id
    )
    theirs = _book(app_db, users["other_student"], future_weekday, "11:00")

    seen = {b.booking_id for b in SuggestionService(app_db).search_bookings(users["student"])}
    assert seen == {mine.booking_id, for_me.booking_id}
    assert SuggestionService(app_db).get_booking(users["student"], theirs.booking_id) is None

    for role in ("staff", "manager"):
        assert len(SuggestionService(app_db).search_bookings(users[role])) == 3


def test_search_filters(app_db, users, future_weekday):
    _book(app_db, users["student"], future_weekday, "09:00")
    other = _book(app_db, users["other_student"], future_weekday, "09:00", resource_id=2)
    BookingService(app_db).cancel_booking(users["other_student"], other.booking_id)

    staff = users["staff"]
    assert [
        b.booking_id
        for b in SuggestionService(app_db).search_bookings(
            staff, BookingFilters(status="Cancelled")
        )
    ] == [other.booking_id]
    assert len(SuggestionService(app_db).search_bookings(staff, BookingFilters(resource_id=2))) == 1
    assert (
        len(
            SuggestionService(app_db).search_bookings(
                staff, BookingFilters(department="Engineering")
            )
        )
        == 1
    )
    assert (
        len(
            SuggestionService(app_db).search_bookings(
                staff, BookingFilters(course="History and Culture")
            )
        )
        == 1
    )
    assert (
        len(
            SuggestionService(app_db).search_bookings(
                staff, BookingFilters(booking_id=other.booking_id)
            )
        )
        == 1
    )
    assert (
        SuggestionService(app_db).search_bookings(
            staff, BookingFilters(end_date=future_weekday.replace(year=2000))
        )
        == []
    )


def test_reference_data(app_db):
    assert [r.name for r in ReferenceService(app_db).list_resources()] == [
        "Computer Lab 1",
        "Study Room 1",
    ]
    assert ReferenceService(app_db).list_departments() == ["Arts and Humanities", "Engineering"]
    assert len(ReferenceService(app_db).list_students()) == 2
    assert ReferenceService(app_db).booking_date_bounds() is None


# ------------------------------------ session attendees and capacity (T2-03)


def test_students_see_only_their_own_session_bookings(app_db, users, future_weekday):
    from conftest import booking_input, make_slot
    from features.bookings.booking_service import BookingService
    from models.booking_requests import BookingFilters

    slot_id = make_slot(app_db, future_weekday)
    service = BookingService(app_db)

    def place(user, **extra):
        return service.create_booking(
            user,
            booking_input(future_weekday, "09:00", "10:00", slot_id=slot_id, reason="Help", **extra),
        )

    mine = place(users["student"])
    made_for_them = place(users["staff"], booked_for_user_id=users["other_student"].user_id)
    place(users["staff"])
    service.create_booking(users["student"], booking_input(future_weekday, "11:00", "12:00"))

    def seen_by(name):
        found = SuggestionService(app_db).search_bookings(
            users[name], BookingFilters(slot_id=slot_id)
        )
        return [booking.booking_id for booking in found]

    assert seen_by("student") == [mine.booking_id]
    assert seen_by("other_student") == [made_for_them.booking_id]
    assert len(seen_by("staff")) == len(seen_by("manager")) == 3
