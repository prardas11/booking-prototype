from booking_app.models import BookingFilters, BookingInput
from booking_app.services import booking_service, reference_service, search_service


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
