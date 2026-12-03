import sqlite3

import pytest

from conftest import booking_input as _input
from features.bookings.booking_service import BookingService
from models.booking_requests import BookingUpdate
from models.errors import PermissionDenied
from repositories.booking_repository import BookingRepository
from repositories.resource_repository import ResourceRepository


def _insert_special_resource(connection):
    connection.execute(
        "INSERT INTO department (department_id, department_name) VALUES (3, 'Biology labs')"
    )
    connection.execute(
        """
        INSERT INTO locations (
            location_id, location_name, location_type, floor, room_num, step_free_access
        )
        VALUES (3, 'Science Building', 'Room', 1, 'B101', 1)
        """
    )
    connection.execute(
        """
        INSERT INTO resources (
            resource_id, location_id, resource_type_id, department_id, name, capacity,
            weekend_open, open_time, close_time
        )
        VALUES (
            3, 3,
            (SELECT resource_type_id FROM resource_type WHERE resource_type_name = 'Study Room'),
            3, 'Biology Lab 1', 4, 1, '08:00', '20:00'
        )
        """
    )
    connection.commit()
    return 3, 3


def test_br37_repository_access_operations(app_db, users):
    department_id, resource_id = _insert_special_resource(app_db)
    repository = ResourceRepository(app_db)

    assert repository.is_special_resource(resource_id) is False
    repository.insert_special_resource_access(department_id, users["student"].user_id)

    assert repository.is_special_resource(resource_id) is True
    assert repository.student_has_access(users["student"].user_id, resource_id) is True
    assert repository.student_has_access(users["other_student"].user_id, resource_id) is False

    repository.delete_special_resource_access(department_id, users["student"].user_id)
    assert repository.is_special_resource(resource_id) is False
    assert repository.student_has_access(users["student"].user_id, resource_id) is False


def test_br37_student_create_requires_department_access(app_db, users, future_weekday):
    department_id, resource_id = _insert_special_resource(app_db)
    ResourceRepository(app_db).insert_special_resource_access(
        department_id, users["other_student"].user_id
    )
    service = BookingService(app_db)

    with pytest.raises(PermissionDenied, match="listed for this department"):
        service.create_booking(users["student"], _input(future_weekday, resource_id=resource_id))

    ResourceRepository(app_db).insert_special_resource_access(
        department_id, users["student"].user_id
    )
    booking = service.create_booking(
        users["student"], _input(future_weekday, resource_id=resource_id)
    )
    assert booking.resource_id == resource_id


def test_br37_student_update_requires_access_but_cancel_does_not(
    app_db, users, future_weekday
):
    department_id, resource_id = _insert_special_resource(app_db)
    ResourceRepository(app_db).insert_special_resource_access(
        department_id, users["other_student"].user_id
    )
    service = BookingService(app_db)
    booking = service.create_booking(users["student"], _input(future_weekday))

    with pytest.raises(PermissionDenied, match="listed for this department"):
        service.update_booking(
            users["student"], booking.booking_id, BookingUpdate(resource_id=resource_id)
        )

    access = ResourceRepository(app_db)
    access.insert_special_resource_access(department_id, users["student"].user_id)
    updated = service.update_booking(
        users["student"], booking.booking_id, BookingUpdate(resource_id=resource_id)
    )
    assert updated.resource_id == resource_id

    access.delete_special_resource_access(department_id, users["student"].user_id)
    with pytest.raises(PermissionDenied, match="listed for this department"):
        service.update_booking(
            users["student"], booking.booking_id, BookingUpdate(reason="Updated reason")
        )

    assert service.cancel_booking(users["student"], booking.booking_id).status == "Cancelled"


def test_br37_staff_booking_for_unlisted_student_is_not_restricted(
    app_db, users, future_weekday
):
    department_id, resource_id = _insert_special_resource(app_db)
    ResourceRepository(app_db).insert_special_resource_access(
        department_id, users["student"].user_id
    )

    booking = BookingService(app_db).create_booking(
        users["staff"],
        _input(
            future_weekday,
            resource_id=resource_id,
            booked_for_user_id=users["other_student"].user_id,
        ),
    )

    assert booking.resource_id == resource_id
    assert booking.attendee_id == users["other_student"].institutional_id


def test_br37_database_trigger_rejects_direct_student_insert(app_db, users, future_weekday):
    department_id, resource_id = _insert_special_resource(app_db)
    ResourceRepository(app_db).insert_special_resource_access(
        department_id, users["other_student"].user_id
    )
    booking_repository = BookingRepository(app_db)
    status_id = app_db.execute(
        "SELECT booking_status_id FROM booking_statuses WHERE booking_status_text = 'Booked'"
    ).fetchone()[0]
    booking_date = future_weekday.isoformat()

    cursor = app_db.execute(
        """
        INSERT INTO bookings (
            user_id, booking_date, start_time, end_time, booking_status_id, booking_reason
        )
        VALUES (?, ?, '10:00', '11:00', ?, 'Study')
        """,
        (users["student"].user_id, booking_date, status_id),
    )
    with pytest.raises(sqlite3.IntegrityError, match="special_resource_access_required"):
        app_db.execute(
            """
            INSERT INTO booking_resource (booking_id, resource_id, quantity)
            VALUES (?, ?, 1)
            """,
            (cursor.lastrowid, resource_id),
        )
    app_db.rollback()

    ResourceRepository(app_db).insert_special_resource_access(
        3, users["student"].user_id
    )
    booking_id = booking_repository.insert_booking(
        user_id=users["student"].user_id,
        resource_id=resource_id,
        booking_date=booking_date,
        start_time="10:00",
        end_time="11:00",
        reason="Study",
        booking_code="400001",
    )
    assert booking_repository.fetch_booking(booking_id) is not None


def test_br37_database_trigger_rejects_direct_student_resource_update(
    app_db, users, future_weekday
):
    department_id, resource_id = _insert_special_resource(app_db)
    ResourceRepository(app_db).insert_special_resource_access(
        department_id, users["other_student"].user_id
    )
    booking = BookingService(app_db).create_booking(users["student"], _input(future_weekday))

    with pytest.raises(sqlite3.IntegrityError, match="special_resource_access_required"):
        app_db.execute(
            "UPDATE booking_resource SET resource_id = ? WHERE booking_id = ?",
            (resource_id, booking.booking_id),
        )
    app_db.rollback()
