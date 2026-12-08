"""Students see bookings on a closed resource: dashboard, Find bookings, Manage booking (T2-05)."""

import sqlite3

import config
from conftest import add_resource, booking_input, close_resource
from features.bookings.booking_service import BookingService

_PAGE_APP = """
from pathlib import Path
import streamlit as st
from endpoints.endpoints import Endpoints
from features.auth.auth_service import AuthService
from frontend.pages.{module} import {cls}
st.session_state.setdefault("_pages", {{}})
{setup}
api = Endpoints(Path({db!r}))
user = AuthService(api._connection).find_user({code!r})
{cls}.render(api, user)
api.close()
"""


def _page(app_db, tmp_path, monkeypatch, module, cls, code="STU000001", setup=""):
    from streamlit.testing.v1 import AppTest

    db_path = tmp_path / f"{module}.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    app = AppTest.from_string(
        _PAGE_APP.format(module=module, cls=cls, db=str(db_path), code=code, setup=setup),
        default_timeout=20,
    ).run()
    assert not app.exception, [error.value for error in app.exception]
    return app, db_path


def _texts(app):
    return " ".join(
        [m.value for m in app.markdown]
        + [w.value for w in app.warning]
        + [c.value for c in app.caption]
    )


def _disrupted(app_db, users, day):
    """Study Room 1 booked by the student, then closed that day; Study Room 2 is free."""
    add_resource(app_db, 3, "Study Room 2", "Study Room", 6)
    booking = BookingService(app_db).create_booking(
        users["student"], booking_input(day, "10:00", "12:00")
    )
    close_resource(app_db, 1, day, "Maintenance")
    return booking


# ------------------------------------------------------------------ dashboard


def test_dashboard_flags_the_booking_with_a_notice_and_suggestions(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    _disrupted(app_db, users, future_weekday)
    app, _ = _page(app_db, tmp_path, monkeypatch, "home_page", "HomePage")

    assert any("1 of your upcoming bookings needs attention" in w.value for w in app.warning)
    texts = _texts(app)
    assert "Resource unavailable" in texts
    assert "Study Room 1 is closed that day (Maintenance)." in texts
    assert "opacity" in texts  # the booking row is greyed out
    labels = [button.label for button in app.button]
    assert "Modify" in labels
    assert "Switch to Study Room 2" in labels


def test_switching_to_a_suggestion_moves_the_booking(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    booking = _disrupted(app_db, users, future_weekday)
    app, db_path = _page(app_db, tmp_path, monkeypatch, "home_page", "HomePage")

    next(b for b in app.button if b.label == "Switch to Study Room 2").click().run()

    assert not app.exception, [error.value for error in app.exception]
    with sqlite3.connect(db_path) as connection:
        assert connection.execute(
            "SELECT resource_id FROM booking_resource WHERE booking_id = ?",
            (booking.booking_id,),
        ).fetchone() == (3,)
    assert not any("needs attention" in w.value for w in app.warning)


def test_unaffected_dashboard_shows_no_notice(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    BookingService(app_db).create_booking(users["student"], booking_input(future_weekday))
    app, _ = _page(app_db, tmp_path, monkeypatch, "home_page", "HomePage")

    assert not any("needs attention" in w.value for w in app.warning)
    assert "Resource unavailable" not in _texts(app)


def test_staff_dashboard_counts_affected_bookings_across_the_service(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    _disrupted(app_db, users, future_weekday)
    app, _ = _page(app_db, tmp_path, monkeypatch, "home_page", "HomePage", code="STF000001")

    assert "**1 booking** across the service" in _texts(app)


# -------------------------------------------------------- Find / Manage booking


def test_find_bookings_marks_the_status_as_resource_unavailable(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    _disrupted(app_db, users, future_weekday)
    app, _ = _page(app_db, tmp_path, monkeypatch, "booking_search_page", "BookingSearchPage")

    statuses = list(app.dataframe[0].value["Status"])
    assert "Booked · resource unavailable" in statuses


def test_manage_booking_flags_the_list_and_the_selected_booking(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    booking = _disrupted(app_db, users, future_weekday)
    app, _ = _page(app_db, tmp_path, monkeypatch, "booking_manage_page", "BookingManagePage")
    assert any(b.label.endswith("| Resource unavailable") for b in app.button)

    setup = (
        f'st.session_state.setdefault("selected_booking_id", {booking.booking_id})\n'
        'st.session_state.setdefault("selected_booking_mode", "view")'
    )
    app, _ = _page(
        app_db, tmp_path, monkeypatch, "booking_manage_page", "BookingManagePage", setup=setup
    )
    assert "Study Room 1 is closed that day (Maintenance)." in _texts(app)
