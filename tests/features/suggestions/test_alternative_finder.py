"""AlternativeFinder: relevant free alternatives for a booking whose resource is unavailable (T2-05)."""

from datetime import datetime, timedelta

from conftest import add_resource, booking_input, close_resource, make_slot
from features.bookings.booking_service import BookingService
from repositories.booking_repository import BookingRepository


def _finder(connection):
    from features.suggestions.alternative_finder import AlternativeFinder

    return AlternativeFinder(connection)


def _rooms(app_db):
    """Study Room 1 (4 seats, the one that becomes unavailable) plus some alternatives."""
    add_resource(app_db, 3, "Study Room 2", "Study Room", 6)
    add_resource(app_db, 4, "Study Room 3", "Study Room", 8)
    add_resource(app_db, 5, "Group-work Space 1", "Group-work Space", 8)
    add_resource(app_db, 6, "Specialist Equipment 1", "Specialist Equipment", 1)
    add_resource(app_db, 7, "Academic Support Session 1", "Academic Support Session", 1)


def _book(app_db, user, day, start="10:00", end="12:00", resource_id=1):
    return BookingService(app_db).create_booking(
        user, booking_input(day, start, end, resource_id=resource_id)
    )


def _names(suggestions):
    return [(s.resource_name, s.start_time, s.end_time, s.match) for s in suggestions]


def test_same_type_at_the_same_time_comes_first_then_similar_spaces(app_db, users, future_weekday):
    _rooms(app_db)
    booking = _book(app_db, users["student"], future_weekday)
    close_resource(app_db, 1, future_weekday)

    suggestions = _finder(app_db).alternatives_for(booking)

    assert _names(suggestions) == [
        ("Study Room 2", "10:00", "12:00", "Same type, same time"),
        ("Study Room 3", "10:00", "12:00", "Same type, same time"),
        ("Group-work Space 1", "10:00", "12:00", "Similar space, same time"),
    ]


def test_busy_closed_and_out_of_service_resources_are_not_suggested(app_db, users, future_weekday):
    _rooms(app_db)
    booking = _book(app_db, users["student"], future_weekday)
    _book(app_db, users["other_student"], future_weekday, "11:00", "12:30", resource_id=3)
    close_resource(app_db, 4, future_weekday)
    app_db.execute("UPDATE resources SET is_active = 0 WHERE resource_id = 5")
    app_db.commit()
    close_resource(app_db, 1, future_weekday)

    suggestions = _finder(app_db).alternatives_for(booking, limit=5)

    assert ("Study Room 2", "10:00", "12:00", "Same type, same time") not in _names(suggestions)
    assert {s.resource_name for s in suggestions} == {"Study Room 2", "Computer Lab 1"}
    # Study Room 2 is offered at the nearest free time instead; the lab is a similar space.
    assert ("Computer Lab 1", "10:00", "12:00", "Similar space, same time") in _names(suggestions)
    # 09:00-11:00 ends just as the other booking starts, and is nearer 10:00 than 12:30.
    assert ("Study Room 2", "09:00", "11:00", "Same type, other time") in _names(suggestions)


def test_equipment_and_session_rooms_are_never_offered_for_a_study_room(app_db, users, future_weekday):
    _rooms(app_db)
    booking = _book(app_db, users["student"], future_weekday)
    close_resource(app_db, 1, future_weekday)

    names = {s.resource_name for s in _finder(app_db).alternatives_for(booking, limit=10)}

    assert "Specialist Equipment 1" not in names
    assert "Academic Support Session 1" not in names


def test_weekday_only_resources_are_not_offered_at_the_weekend(app_db, users):
    from conftest import next_weekday

    saturday = next_weekday(5)
    booking = _book(app_db, users["student"], saturday)
    close_resource(app_db, 1, saturday)

    names = {s.resource_name for s in _finder(app_db).alternatives_for(booking, limit=10)}

    assert "Computer Lab 1" not in names  # weekday-only in the fixture


def test_nothing_is_suggested_when_every_resource_is_closed(app_db, users, future_weekday):
    _rooms(app_db)
    booking = _book(app_db, users["student"], future_weekday)
    close_resource(app_db, None, future_weekday, "Bank holiday")

    assert _finder(app_db).alternatives_for(booking) == []


def test_later_times_today_only(app_db, users):
    _rooms(app_db)
    now = datetime(2030, 6, 5, 13, 10)  # a Wednesday afternoon
    booking_id = BookingRepository(app_db).insert_booking(
        user_id=1, resource_id=1, booking_date=now.date().isoformat(),
        start_time="15:00", end_time="16:00", reason="Study", booking_code="900001",
    )
    app_db.commit()
    for resource_id in (3, 4, 5, 2):  # every alternative is busy at 15:00
        BookingRepository(app_db).insert_booking(
            user_id=2, resource_id=resource_id, booking_date=now.date().isoformat(),
            start_time="15:00", end_time="16:00", reason="Busy",
            booking_code=f"90000{resource_id + 1}",
        )
    app_db.commit()
    close_resource(app_db, 1, now.date())
    booking = BookingRepository(app_db).fetch_booking(booking_id)

    suggestions = _finder(app_db).alternatives_for(booking, now=now)

    assert suggestions and all(s.start_time >= "13:30" for s in suggestions)
    assert suggestions[0].match == "Same type, other time"


def test_a_session_place_gets_other_sessions_with_free_places(app_db, users, future_weekday):
    _rooms(app_db)
    closed_slot = make_slot(app_db, future_weekday, resource_id=7)
    same_day = make_slot(app_db, future_weekday, "13:00", "14:00", max_attendees=5, resource_id=7)
    full = make_slot(app_db, future_weekday + timedelta(days=1), max_attendees=1, resource_id=7)
    later = make_slot(app_db, future_weekday + timedelta(days=2), resource_id=7)
    service = BookingService(app_db)
    place = service.create_booking(
        users["student"],
        booking_input(future_weekday, "09:00", "10:00", resource_id=7, slot_id=closed_slot, reason="Help"),
    )
    service.create_booking(
        users["other_student"],
        booking_input(future_weekday + timedelta(days=1), "09:00", "10:00", resource_id=7,
                      slot_id=full, reason="Help"),
    )
    close_resource(app_db, 7, future_weekday)

    suggestions = _finder(app_db).alternatives_for(place)

    assert [s.slot_id for s in suggestions] == [later]
    assert suggestions[0].match == "Another session"
    assert same_day not in [s.slot_id for s in suggestions]  # same day, but the room is closed


# --------------------------------------- special resource access (BR-37)


def _make_special(connection, resource_id, listed_user_ids=()):
    """Move a resource into its own special department, listing the given users."""
    department_id = connection.execute(
        "INSERT INTO department (department_name) VALUES (?)", (f"Special {resource_id}",)
    ).lastrowid
    connection.execute(
        "UPDATE resources SET department_id = ? WHERE resource_id = ?", (department_id, resource_id)
    )
    connection.executemany(
        "INSERT INTO special_resource_access (department_id, user_id) VALUES (?, ?)",
        [(department_id, user_id) for user_id in listed_user_ids],
    )
    connection.commit()


def test_special_resources_are_not_suggested_to_students_who_are_not_listed(
    app_db, users, future_weekday
):
    _rooms(app_db)
    booking = _book(app_db, users["student"], future_weekday)
    _make_special(app_db, 5, listed_user_ids=[users["other_student"].user_id])
    close_resource(app_db, 1, future_weekday)

    suggestions = _finder(app_db).alternatives_for(booking, limit=5)

    assert "Group-work Space 1" not in {s.resource_name for s in suggestions}


def test_special_resources_are_suggested_to_listed_students(app_db, users, future_weekday):
    _rooms(app_db)
    booking = _book(app_db, users["student"], future_weekday)
    _make_special(app_db, 5, listed_user_ids=[users["student"].user_id])
    close_resource(app_db, 1, future_weekday)

    suggestions = _finder(app_db).alternatives_for(booking, limit=5)

    assert ("Group-work Space 1", "10:00", "12:00", "Similar space, same time") in _names(suggestions)
