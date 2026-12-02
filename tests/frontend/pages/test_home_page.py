"""HomePage: affected advance bookings are greyed out with Modify and suggestions (T2-05)."""

import sqlite3

import config
from conftest import add_resource, booking_input, close_resource
from features.bookings.booking_service import BookingService


def _dashboard(app_db, tmp_path, monkeypatch, code="STU000001"):
    from streamlit.testing.v1 import AppTest

    db_path = tmp_path / "dashboard.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    app_code = f"""
from pathlib import Path
import streamlit as st
from endpoints.endpoints import Endpoints
from frontend.pages.home_page import HomePage
st.session_state.setdefault("_pages", {{}})
api = Endpoints(Path({str(db_path)!r}))
user = api.current_user({code!r})
HomePage.render(api, user)
api.close()
"""
    app = AppTest.from_string(app_code, default_timeout=20).run()
    assert not app.exception
    return app, db_path


def _texts(app):
    return " ".join(
        [m.value for m in app.markdown] + [w.value for w in app.warning] + [c.value for c in app.caption]
    )


def _disrupted(app_db, users, day):
    add_resource(app_db, 3, "Study Room 2", "Study Room", 6)
    booking = BookingService(app_db).create_booking(users["student"], booking_input(day, "10:00", "12:00"))
    close_resource(app_db, 1, day, "Maintenance")
    return booking


def test_dashboard_pops_up_once_and_keeps_a_notice(app_db, users, future_weekday, tmp_path, monkeypatch):
    _disrupted(app_db, users, future_weekday)
    app, _ = _dashboard(app_db, tmp_path, monkeypatch)

    assert "need your attention" in _texts(app)  # the pop-up
    assert any("1 of your upcoming bookings needs attention" in w.value for w in app.warning)

    app.run()  # the pop-up is shown once per sign-in; the notice stays
    assert not app.exception
    assert "need your attention" not in _texts(app)
    assert any("needs attention" in w.value for w in app.warning)


def test_affected_booking_is_greyed_out_with_modify_and_suggestions(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    booking = _disrupted(app_db, users, future_weekday)
    app, db_path = _dashboard(app_db, tmp_path, monkeypatch)
    app.run()  # past the pop-up

    texts = _texts(app)
    assert "Resource unavailable" in texts
    assert "Study Room 1 is closed that day (Maintenance)." in texts
    assert "opacity" in texts  # the booking row itself is greyed out
    labels = [button.label for button in app.button]
    assert "Modify" in labels
    assert "Switch to Study Room 2" in labels

    next(b for b in app.button if b.label == "Switch to Study Room 2").click().run()

    assert not app.exception
    with sqlite3.connect(db_path) as connection:
        assert connection.execute(
            "SELECT resource_id FROM booking_resource WHERE booking_id = ?", (booking.booking_id,)
        ).fetchone() == (3,)
    assert any("moved to Study Room 2" in s.value for s in app.success)


def test_unaffected_dashboard_shows_no_notice(app_db, users, future_weekday, tmp_path, monkeypatch):
    BookingService(app_db).create_booking(users["student"], booking_input(future_weekday))
    app, _ = _dashboard(app_db, tmp_path, monkeypatch)

    assert not any("needs attention" in w.value for w in app.warning)
    assert "Resource unavailable" not in _texts(app)
