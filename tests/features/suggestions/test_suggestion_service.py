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
