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


def _book(app_db, user, day, start="10:00", end="11:00", **extra):
    return BookingViewModel(Endpoints(connection=app_db)).create_booking(
        user,
        BookingInput(
            resource_id=1, booking_date=day, start_time=start, end_time=end, reason="Study", **extra
        ),
    )


def test_my_bookings_includes_cancelled_and_is_scoped_to_the_user(app_db, users, future_weekday):
    view_model = BookingViewModel(Endpoints(connection=app_db))
    own = _book(app_db, users["student"], future_weekday)
    view_model.cancel_booking(users["student"], own.booking_id)
    _book(app_db, users["other_student"], future_weekday, start="12:00", end="13:00")

    mine = view_model.my_bookings(users["student"])

    assert [b.booking_id for b in mine] == [own.booking_id]
    assert mine[0].status == "Cancelled"


def test_staff_my_bookings_only_lists_bookings_they_own(app_db, users, future_weekday):
    _book(app_db, users["student"], future_weekday)
    for_student = _book(
        app_db,
        users["staff"],
        future_weekday,
        start="12:00",
        end="13:00",
        booked_for_user_id=users["student"].user_id,
    )

    mine = BookingViewModel(Endpoints(connection=app_db)).my_bookings(users["staff"])

    assert [b.booking_id for b in mine] == [for_student.booking_id]


# ------------------------------------------- session slots (T2-02)


def test_view_model_lists_sessions_and_books_a_place(app_db, users, future_weekday):
    from conftest import make_slot

    slot_id = make_slot(app_db, future_weekday, max_attendees=1)
    view_model = BookingViewModel(Endpoints(connection=app_db))

    [slot] = view_model.upcoming_session_slots()
    booking = view_model.create_booking(users["student"], BookingInput.for_slot(slot, "Help"))

    assert booking.slot_id == slot_id
    assert view_model.session_slot(slot_id).is_full
    assert [s.slot_id for s in view_model.session_slots(start_date=future_weekday)] == [slot_id]


# ------------------------------------ session attendees and capacity (T2-03)


def test_session_places_are_limited_to_what_each_role_may_see(app_db, users, future_weekday):
    from conftest import make_slot

    slot_id = make_slot(app_db, future_weekday)
    view_model = BookingViewModel(Endpoints(connection=app_db))
    slot = view_model.session_slot(slot_id)
    mine = view_model.create_booking(users["student"], BookingInput.for_slot(slot, "Help"))
    view_model.create_booking(users["other_student"], BookingInput.for_slot(slot, "Help"))

    assert [b.booking_id for b in view_model.session_places(users["student"], slot_id)] == [
        mine.booking_id
    ]
    assert len(view_model.session_places(users["staff"], slot_id)) == 2
    assert len(view_model.session_places(users["manager"], slot_id)) == 2


# ------------------------------- unavailable-resource suggestions (T2-05)


def test_view_model_passes_alerts_and_availability_actions_through(app_db, users, future_weekday):
    from conftest import add_resource

    add_resource(app_db, 3, "Study Room 2", "Study Room", 6)
    view_model = BookingViewModel(Endpoints(connection=app_db))
    booking = _book(app_db, users["student"], future_weekday)

    assert view_model.close_resource_for_day(users["staff"], 1, future_weekday, "Leak") == 1
    [alert] = view_model.booking_alerts(users["student"])
    assert alert.message == "Study Room 1 is closed that day (Leak)."
    assert len(view_model.all_booking_alerts(users["staff"])) == 1
    assert len(view_model.resource_unavailability(users["staff"])) == 1

    moved = view_model.switch_booking_resource(users["student"], booking.booking_id, alert.suggestions[0])
    assert moved.resource_id == 3
    view_model.reopen_resource_day(users["staff"], 1, future_weekday)
    assert view_model.take_resource_out_of_service(users["staff"], 1) == 0
    view_model.return_resource_to_service(users["staff"], 1)
