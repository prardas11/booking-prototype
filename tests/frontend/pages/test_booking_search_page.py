"""BookingSearchPage: session places stand out from individual bookings (T2-02)."""

from conftest import booking_input, make_slot
from features.bookings.booking_service import BookingService
from frontend.pages.booking_search_page import BookingSearchPage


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
