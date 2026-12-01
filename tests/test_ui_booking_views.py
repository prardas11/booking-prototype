import sqlite3
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

from booking_app import ui
from booking_app.models import BookingInput
from booking_app.pages.booking_create import _unowned_intervals
from booking_app.services import booking_service, search_service


def _booking(app_db, users, day, start="10:00", resource_id=1):
    return booking_service.create_booking(
        app_db,
        users["student"],
        BookingInput(
            resource_id=resource_id,
            booking_date=day,
            start_time=start,
            end_time=f"{int(start[:2]) + 1:02d}:00",
            reason="Study",
        ),
    )


def test_booking_categories_split_active_cancelled_and_past(
    app_db, users, future_weekday
):
    active = _booking(app_db, users, future_weekday)
    today_active = replace(active, booking_date=date.today().isoformat())
    old_booking = replace(
        active,
        booking_id=active.booking_id + 1,
        booking_date=(date.today() - timedelta(days=1)).isoformat(),
    )
    cancelled = replace(active, booking_id=active.booking_id + 2, status="Cancelled")
    attended = replace(active, booking_id=active.booking_id + 3, status="Attended")

    categories = ui.categorize_bookings(
        [today_active, old_booking, cancelled, attended], today=date.today()
    )

    assert [booking.booking_id for booking in categories["active"]] == [
        today_active.booking_id
    ]
    assert [booking.booking_id for booking in categories["cancelled"]] == [
        cancelled.booking_id
    ]
    assert {booking.booking_id for booking in categories["past"]} == {
        old_booking.booking_id,
        attended.booking_id,
    }


def test_booking_sort_supports_scheduled_and_created_dates(
    app_db, users, future_weekday
):
    first = _booking(app_db, users, future_weekday, start="10:00")
    second = _booking(app_db, users, future_weekday, start="12:00", resource_id=2)
    first = replace(first, created_at="2026-01-01 09:00:00")
    second = replace(second, created_at="2026-02-01 09:00:00")

    assert ui.sort_bookings([second, first])[0].booking_id == first.booking_id
    assert (
        ui.sort_bookings([first, second], "Created on")[0].booking_id
        == second.booking_id
    )


def test_navigation_cleanup_resets_booking_views_but_keeps_preferences():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string(
        """
import streamlit as st
from booking_app import ui
ui.clear_booking_navigation_state()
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
    assert ui.format_date("2026-11-30") == "30/Nov/2026"
    assert ui.format_time("13:05", "24-hour") == "13:05"
    assert ui.format_time("13:05", "12-hour") == "1:05 PM"
    assert ui.format_time("00:30", "12-hour") == "12:30 AM"
    assert ui._format_error_display(
        "That time 13:05 on 2026-11-30 is unavailable.", "12-hour"
    ) == (
        "That time 1:05 PM on 30/Nov/2026 is unavailable."
    )


def test_unowned_busy_intervals_respect_adjacent_owned_bookings():
    assert _unowned_intervals([("09:00", "11:00")], [(540, 600), (600, 660)]) == []
    assert _unowned_intervals([("09:00", "11:00")], [(540, 600)]) == [
        ("10:00", "11:00")
    ]


def test_cancel_dialog_uses_a_fresh_connection(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    from streamlit.testing.v1 import AppTest

    from booking_app import config
    from booking_app.db import get_connection

    booking = _booking(app_db, users, future_weekday)
    db_path = tmp_path / "dialog.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)

    app_code = f"""
from pathlib import Path
from booking_app import auth
from booking_app.db import get_connection
from booking_app.pages.booking_manage import _cancel_dialog
connection = get_connection(Path({str(db_path)!r}))
user = auth.authenticate(connection, "STU000001")
connection.close()
_cancel_dialog(user, {booking.booking_id})
"""
    app = AppTest.from_string(app_code, default_timeout=10).run()
    assert not app.exception
    assert "Yes, cancel booking" in [button.label for button in app.button]

    app.button[0].click().run()
    assert not app.exception

    connection = get_connection(db_path)
    try:
        cancelled = search_service.get_booking(
            connection,
            users["student"],
            booking.booking_id,
        )
        assert cancelled is not None
        assert cancelled.status == "Cancelled"
    finally:
        connection.close()


def test_delete_dialog_uses_a_fresh_connection(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    from streamlit.testing.v1 import AppTest

    from booking_app import config
    from booking_app.db import get_connection

    booking = _booking(app_db, users, future_weekday)
    booking_service.cancel_booking(app_db, users["student"], booking.booking_id)
    db_path = tmp_path / "delete-dialog.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)

    app_code = f"""
from pathlib import Path
from booking_app import auth
from booking_app.db import get_connection
from booking_app.pages.booking_manage import _delete_dialog
connection = get_connection(Path({str(db_path)!r}))
user = auth.authenticate(connection, "STF000001")
connection.close()
_delete_dialog(user, {booking.booking_id})
"""
    app = AppTest.from_string(app_code, default_timeout=10).run()
    assert not app.exception
    assert "Delete booking" in [button.label for button in app.button]

    app.button[0].click().run()
    assert not app.exception

    connection = get_connection(db_path)
    try:
        assert search_service.get_booking(
            connection,
            users["staff"],
            booking.booking_id,
        ) is None
    finally:
        connection.close()
