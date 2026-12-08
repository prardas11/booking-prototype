from datetime import date, timedelta
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import frontend.ui as ui_module
from features.bookings.booking_service import BookingService
from frontend.ui import Ui
from models.booking_requests import BookingInput
from models.date_range import DateRange
from models.errors import BookingError, PermissionDenied, ValidationError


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


def test_status_fallbacks_date_tile_and_empty_initials():
    assert "Custom" in Ui.status_badge("Custom")
    assert "color: #2B2630" in Ui.status_cell_style("Custom")
    assert "10" in Ui.date_tile(date(2026, 12, 10))
    assert Ui.initials("") == "?"


def test_user_card_and_style_injection_render_html(monkeypatch, users):
    html = Mock()
    monkeypatch.setattr(ui_module.st, "html", html)

    Ui.inject_styles()
    Ui.user_card(users["student"])

    assert html.call_count == 2
    assert "Synthetic Student 001" in html.call_args.args[0]
    assert "SS" in html.call_args.args[0]


def test_period_options_choose_distant_peak_and_default_to_it():
    today = date.today()
    peak_day = today - timedelta(days=120)
    api = Mock()
    api.daily_booking_counts.return_value = {peak_day: 20, today: 1}

    options, default = Ui.period_options(api)

    assert default == 1
    assert any(label.startswith("Most active") for label in options)
    assert any(label.startswith("All bookings") for label in options)
    assert Ui.default_period(api) == list(options.values())[default]


def test_period_picker_handles_custom_and_incomplete_ranges(monkeypatch):
    start = date(2026, 11, 1)
    end = date(2026, 11, 30)
    monkeypatch.setattr(Ui, "period_options", Mock(return_value=({"Custom range": None}, 0)))
    monkeypatch.setattr(ui_module.st, "selectbox", Mock(return_value="Custom range"))
    date_input = Mock(return_value=(start, end))
    monkeypatch.setattr(ui_module.st, "date_input", date_input)
    caption = Mock()
    info = Mock()
    monkeypatch.setattr(ui_module.st, "caption", caption)
    monkeypatch.setattr(ui_module.st, "info", info)
    api = Mock()
    api.booking_date_bounds.return_value = (start, end)

    assert Ui.period_picker(api, "analytics") == DateRange(start, end)
    caption.assert_called_once()

    date_input.return_value = start
    assert Ui.period_picker(api, "analytics") is None
    assert caption.call_args.args == ("Choose both a start and an end date.",)
    info.assert_not_called()


def test_navigation_helpers_store_state_and_render_headers(monkeypatch):
    state = {"_pages": {"manage": "manage-page"}}
    switch_page = Mock()
    columns = [Mock(), Mock()]
    monkeypatch.setattr(ui_module.st, "session_state", state)
    monkeypatch.setattr(ui_module.st, "switch_page", switch_page)
    monkeypatch.setattr(ui_module.st, "columns", Mock(return_value=columns))

    Ui.navigate_to_booking(42, mode="modify", tab="Past bookings", confirm_cancel=True)
    Ui.booking_table_header(["Date", "Resource"], [1, 2])

    assert state["selected_booking_id"] == 42
    assert state["selected_booking_mode"] == "modify"
    assert state["manage_default_tab"] == "Past bookings"
    assert state["pending_cancel_booking_id"] == 42
    switch_page.assert_called_once_with("manage-page")
    assert all(column.markdown.called for column in columns)


def test_flash_and_theme_helpers_cover_supported_states(monkeypatch):
    state = {}
    success, info, error = Mock(), Mock(), Mock()
    monkeypatch.setattr(ui_module.st, "session_state", state)
    monkeypatch.setattr(ui_module.st, "success", success)
    monkeypatch.setattr(ui_module.st, "info", info)
    monkeypatch.setattr(ui_module.st, "error", error)
    monkeypatch.setattr(
        ui_module.st, "context", SimpleNamespace(theme=SimpleNamespace(type="dark"))
    )

    assert Ui.is_dark()
    Ui.flash("Saved")
    Ui.show_flash()
    Ui.flash("Note", "info")
    Ui.show_flash()
    Ui.flash("Failed", "error")
    Ui.show_flash()

    success.assert_called_once()
    info.assert_called_once()
    error.assert_called_once()
    assert state == {}
    monkeypatch.setattr(ui_module.st, "context", SimpleNamespace())
    assert not Ui.is_dark()


def test_show_error_formats_supported_errors_and_reraises_unknown(monkeypatch):
    error = Mock()
    monkeypatch.setattr(ui_module.st, "error", error)
    monkeypatch.setattr(
        ui_module.st, "session_state", {"time_display_format": "12-hour"}
    )

    Ui.show_error(ValidationError(["Invalid date 2026-02-31"]))
    Ui.show_error(PermissionDenied("Not allowed at 13:15"))
    Ui.show_error(BookingError("Unavailable on 2026-02-28 at 09:00"))

    assert error.call_count == 3
    assert "2026-02-31" in error.call_args_list[0].args[0]
    assert "1:15 PM" in error.call_args_list[1].args[0]
    with pytest.raises(RuntimeError, match="unexpected"):
        Ui.show_error(RuntimeError("unexpected"))
