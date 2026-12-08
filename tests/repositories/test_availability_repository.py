"""AvailabilityRepository: closures, out-of-service resources and affected bookings (T2-05)."""

from datetime import date, timedelta

from conftest import booking_input, close_resource
from features.bookings.booking_service import BookingService


def _repository(connection):
    from repositories.availability_repository import AvailabilityRepository

    return AvailabilityRepository(connection)


def _book(connection, user, day, start="10:00", end="11:00", resource_id=1):
    return BookingService(connection).create_booking(
        user, booking_input(day, start, end, resource_id=resource_id)
    )


def test_bookings_on_a_closed_date_need_attention_with_the_closure_reason(app_db, users, future_weekday):
    affected = _book(app_db, users["student"], future_weekday)
    _book(app_db, users["student"], future_weekday + timedelta(days=1))  # another day: fine
    close_resource(app_db, 1, future_weekday, "Flooded")

    rows = _repository(app_db).fetch_attention(today=date.today())

    assert rows == [(affected.booking_id, "closed_date", "Flooded")]


def test_out_of_service_resource_flags_every_future_booking(app_db, users, future_weekday):
    first = _book(app_db, users["student"], future_weekday)
    second = _book(app_db, users["other_student"], future_weekday + timedelta(days=1))
    repository = _repository(app_db)

    repository.set_resource_active(1, False)
    app_db.commit()

    assert repository.fetch_attention(today=date.today()) == [
        (first.booking_id, "resource_inactive", None),
        (second.booking_id, "resource_inactive", None),
    ]


def test_attention_skips_cancelled_and_past_bookings_and_can_filter_by_owner(
    app_db, users, future_weekday
):
    service = BookingService(app_db)
    mine = _book(app_db, users["student"], future_weekday)
    theirs = _book(app_db, users["other_student"], future_weekday, "12:00", "13:00")
    cancelled = _book(app_db, users["student"], future_weekday, "14:00", "15:00")
    service.cancel_booking(users["student"], cancelled.booking_id)
    close_resource(app_db, 1, future_weekday)
    repository = _repository(app_db)

    assert [r[0] for r in repository.fetch_attention(today=date.today())] == [
        mine.booking_id, theirs.booking_id,
    ]
    assert [r[0] for r in repository.fetch_attention(today=date.today(), owner_id=1)] == [
        mine.booking_id
    ]
    assert repository.fetch_attention(today=future_weekday + timedelta(days=1)) == []


def test_closures_can_be_added_checked_listed_and_removed(app_db, future_weekday):
    repository = _repository(app_db)

    repository.insert_closure(2, future_weekday, "Exam setup")
    app_db.commit()

    assert repository.is_closed(2, future_weekday)
    assert not repository.is_closed(1, future_weekday)
    [item] = repository.fetch_unavailability(today=date.today())
    assert (item.resource_id, item.resource_name, item.kind, item.closure_date, item.reason) == (
        2, "Computer Lab 1", "closed_date", future_weekday.isoformat(), "Exam setup",
    )

    assert repository.delete_closure(2, future_weekday) == 1
    app_db.commit()
    assert not repository.is_closed(2, future_weekday)


def test_a_closure_for_every_resource_closes_each_one(app_db, future_weekday):
    close_resource(app_db, None, future_weekday, "Bank holiday")

    assert _repository(app_db).is_closed(1, future_weekday)
    assert _repository(app_db).is_closed(2, future_weekday)


def test_out_of_service_resources_are_listed(app_db):
    repository = _repository(app_db)
    repository.set_resource_active(2, False)
    app_db.commit()

    [item] = repository.fetch_unavailability(today=date.today())

    assert (item.resource_id, item.kind, item.closure_date) == (2, "out_of_service", None)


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


def test_special_resources_are_blocked_only_for_students_who_are_not_listed(app_db, users):
    _make_special(app_db, 2, listed_user_ids=[users["other_student"].user_id])
    repository = _repository(app_db)

    assert repository.fetch_blocked_special_resources(users["student"].user_id) == {2}
    assert repository.fetch_blocked_special_resources(users["other_student"].user_id) == set()
    assert repository.fetch_blocked_special_resources(users["staff"].user_id) == set()


def test_closure_reason_is_none_when_open_and_the_reason_when_closed(app_db, future_weekday):
    repository = _repository(app_db)
    assert repository.closure_reason(1, future_weekday) is None

    close_resource(app_db, 1, future_weekday, "Maintenance")
    assert repository.closure_reason(1, future_weekday) == "Maintenance"
    assert repository.closure_reason(2, future_weekday) is None

    app_db.execute(
        "INSERT INTO resource_closure (closure_date, resource_id, reason) VALUES (?, 2, NULL)",
        ((future_weekday + timedelta(days=7)).isoformat(),),
    )
    assert repository.closure_reason(2, future_weekday + timedelta(days=7)) == ""


def test_closure_reason_covers_a_closure_for_every_resource(app_db, future_weekday):
    close_resource(app_db, None, future_weekday, "Bank holiday")
    assert _repository(app_db).closure_reason(2, future_weekday) == "Bank holiday"
