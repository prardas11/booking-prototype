from booking_app.models import BookingInput, BookingUpdate
from booking_app.viewmodels import auth_view_model, booking_view_model


def test_auth_viewmodel_exposes_role_capabilities(users):
    student_access = auth_view_model.access_for(users["student"])
    staff_access = auth_view_model.access_for(users["staff"])
    manager_access = auth_view_model.access_for(users["manager"])

    assert student_access.can_create_booking
    assert not student_access.can_book_for_others
    assert staff_access.can_create_booking
    assert staff_access.can_book_for_others
    assert staff_access.can_record_attendance
    assert manager_access.can_view_analytics
    assert manager_access.can_export
    assert not manager_access.can_create_booking


def test_booking_viewmodel_coordinates_create_read_update_and_cancel(
    app_db, users, future_weekday
):
    student = users["student"]
    booking = booking_view_model.create_booking(
        app_db,
        student,
        BookingInput(
            resource_id=1,
            booking_date=future_weekday,
            start_time="10:00",
            end_time="11:00",
            reason="ViewModel workflow",
        ),
    )

    assert booking_view_model.get_booking(app_db, student, booking.booking_id) == booking
    assert auth_view_model.booking_access_for(student, booking).can_update

    updated = booking_view_model.update_booking(
        app_db,
        student,
        booking.booking_id,
        BookingUpdate(reason="Updated through ViewModel"),
    )
    assert updated.reason == "Updated through ViewModel"

    cancelled = booking_view_model.cancel_booking(
        app_db, student, booking.booking_id
    )
    assert cancelled.status == "Cancelled"
