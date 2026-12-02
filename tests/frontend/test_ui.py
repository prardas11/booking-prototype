from dataclasses import replace
from datetime import date, timedelta
from features.bookings.booking_service import BookingService
from frontend.ui import Ui
from models.booking_requests import BookingInput


def _booking(app_db, users, day, start="10:00", resource_id=1):
    return BookingService(app_db).create_booking(
        users["student"],
        BookingInput(
            resource_id=resource_id,
            booking_date=day,
            start_time=start,
            end_time=f"{int(start[:2]) + 1:02d}:00",
            reason="Study",
        ),
    )


def test_booking_categories_split_active_cancelled_and_past(app_db, users, future_weekday):
    active = _booking(app_db, users, future_weekday)
    today_active = replace(active, booking_date=date.today().isoformat())
    old_booking = replace(
        active,
        booking_id=active.booking_id + 1,
        booking_date=(date.today() - timedelta(days=1)).isoformat(),
    )
    cancelled = replace(active, booking_id=active.booking_id + 2, status="Cancelled")
    attended = replace(active, booking_id=active.booking_id + 3, status="Attended")

    categories = Ui.categorize_bookings(
        [today_active, old_booking, cancelled, attended], today=date.today()
    )

    assert [booking.booking_id for booking in categories["active"]] == [today_active.booking_id]
    assert [booking.booking_id for booking in categories["cancelled"]] == [cancelled.booking_id]
    assert {booking.booking_id for booking in categories["past"]} == {
        old_booking.booking_id,
        attended.booking_id,
    }


def test_booking_sort_supports_scheduled_and_created_dates(app_db, users, future_weekday):
    first = _booking(app_db, users, future_weekday, start="10:00")
    second = _booking(app_db, users, future_weekday, start="12:00", resource_id=2)
    first = replace(first, created_at="2026-01-01 09:00:00")
    second = replace(second, created_at="2026-02-01 09:00:00")

    assert Ui.sort_bookings([second, first])[0].booking_id == first.booking_id
    assert Ui.sort_bookings([first, second], "Created on")[0].booking_id == second.booking_id


def test_navigation_cleanup_resets_booking_views_but_keeps_preferences():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string(
        """
import streamlit as st
from frontend.ui import Ui
Ui.clear_booking_navigation_state()
"""
    )
    for key in (
        "create_success",
        "selected_booking_id",
        "selected_booking_mode",
        "manage_default_tab",
        "pending_cancel_booking_id",
        "pending_delete_booking_id",
        "manage_booking_tabs",
    ):
        app.session_state[key] = "stale"
    app.session_state["time_display_format"] = "12-hour"
    app.run()

    assert not app.exception
    assert not any(
        key in app.session_state
        for key in (
            "create_success",
            "selected_booking_id",
            "selected_booking_mode",
            "manage_default_tab",
            "pending_cancel_booking_id",
            "pending_delete_booking_id",
            "manage_booking_tabs",
        )
    )
    assert app.session_state["time_display_format"] == "12-hour"


def test_display_date_and_time_formats():
    assert Ui.format_date("2026-11-30") == "30/Nov/2026"
    assert Ui.format_time("13:05", "24-hour") == "13:05"
    assert Ui.format_time("13:05", "12-hour") == "1:05 PM"
    assert Ui.format_time("00:30", "12-hour") == "12:30 AM"
    assert Ui._format_error_display("That time 13:05 on 2026-11-30 is unavailable.", "12-hour") == (
        "That time 1:05 PM on 30/Nov/2026 is unavailable."
    )


def test_window_total_counts_inclusive_range():
    from datetime import date as _date

    counts = {_date(2025, 10, 1): 3, _date(2025, 10, 30): 2, _date(2025, 11, 1): 5}
    assert Ui._window_total(counts, _date(2025, 10, 30), 30) == 5
    assert Ui._window_total(counts, _date(2025, 11, 1), 30) == 7


def test_busiest_window_picks_the_densest_30_days():
    from datetime import date as _date

    counts = {_date(2025, 9, 1): 1, _date(2025, 10, 10): 40, _date(2025, 10, 20): 40,
              _date(2026, 12, 7): 2}
    window = Ui._busiest_window(counts, 30)
    assert window.end == _date(2025, 10, 20)
    assert window.start == _date(2025, 9, 21)


def test_busiest_window_without_bookings():
    assert Ui._busiest_window({}, 30) is None
