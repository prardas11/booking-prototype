from endpoints.endpoints import Endpoints
from frontend.viewmodels.auth_view_model import AuthViewModel
from frontend.viewmodels.booking_view_model import BookingViewModel
from models.booking_requests import BookingInput, BookingUpdate


def test_booking_viewmodel_coordinates_create_read_update_and_cancel(app_db, users, future_weekday):
    student = users["student"]
    booking = BookingViewModel(Endpoints(connection=app_db)).create_booking(
        student,
        BookingInput(
            resource_id=1,
            booking_date=future_weekday,
            start_time="10:00",
            end_time="11:00",
            reason="ViewModel workflow",
        ),
    )

    assert (
        BookingViewModel(Endpoints(connection=app_db)).get_booking(student, booking.booking_id)
        == booking
    )
    assert AuthViewModel.booking_access_for(student, booking).can_update

    updated = BookingViewModel(Endpoints(connection=app_db)).update_booking(
        student,
        booking.booking_id,
        BookingUpdate(reason="Updated through ViewModel"),
    )
    assert updated.reason == "Updated through ViewModel"

    cancelled = BookingViewModel(Endpoints(connection=app_db)).cancel_booking(
        student, booking.booking_id
    )
    assert cancelled.status == "Cancelled"
