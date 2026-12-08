"""BookingSearchPage: session places stand out from individual bookings (T2-02)."""

from types import SimpleNamespace
from unittest.mock import Mock

from conftest import booking_input, make_slot
from conftest import authenticated_page_app
from features.bookings.booking_service import BookingService
from frontend.pages.booking_search_page import BookingSearchPage
import frontend.pages.booking_search_page as search_page_module


def test_results_table_labels_session_places_and_individual_bookings(
    app_db, users, future_weekday
):
    slot_id = make_slot(app_db, future_weekday)
    service = BookingService(app_db)
    place = service.create_booking(
        users["student"],
        booking_input(future_weekday, "09:00", "10:00", slot_id=slot_id, reason="Help"),
    )
    individual = service.create_booking(users["student"], booking_input(future_weekday, "11:00", "12:00"))

    table = BookingSearchPage._results_table([place, individual], users["student"])

    assert list(table["Kind"]) == ["Session place", "Individual"]


def test_student_search_renders_owned_results(app_db, users, future_weekday, disk_db):
    BookingService(app_db).create_booking(
        users["student"],
        booking_input(future_weekday, "10:00", "11:00", reason="Study"),
    )
    app = authenticated_page_app(
        disk_db(), "booking_search_page", "BookingSearchPage", "STU000001"
    ).run()

    assert not app.exception, [error.value for error in app.exception]
    assert any("your own bookings" in item.value for item in app.caption)
    assert app.dataframe


def test_staff_search_includes_people_filters_and_booking_results(
    app_db, users, future_weekday, disk_db
):
    BookingService(app_db).create_booking(
        users["student"],
        booking_input(future_weekday, "10:00", "11:00", reason="Study"),
    )
    app = authenticated_page_app(
        disk_db(), "booking_search_page", "BookingSearchPage", "STF000001"
    ).run()

    assert not app.exception, [error.value for error in app.exception]
    assert {widget.label for widget in app.selectbox} >= {
        "Resource",
        "Status",
        "Department",
        "Course",
        "Sort by",
    }
    assert app.dataframe


def test_opening_search_result_clears_selection_and_uses_read_only_mode(
    monkeypatch, app_db, users, future_weekday
):
    booking = BookingService(app_db).create_booking(
        users["student"],
        booking_input(future_weekday, "10:00", "11:00", reason="Study"),
    )
    state = {"search_results_table": "selected"}
    navigate = Mock()
    monkeypatch.setattr(search_page_module.st, "session_state", state)
    monkeypatch.setattr(
        search_page_module.AuthViewModel,
        "booking_access_for",
        Mock(return_value=SimpleNamespace(can_update=False)),
    )
    monkeypatch.setattr(search_page_module.Ui, "booking_category", Mock(return_value="active"))
    monkeypatch.setattr(search_page_module.Ui, "navigate_to_booking", navigate)

    BookingSearchPage._open_booking(booking, users["manager"])

    assert state == {}
    navigate.assert_called_once_with(
        booking.booking_id,
        mode="view",
        tab="Active bookings",
    )
