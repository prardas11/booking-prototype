"""SessionsPage: capacity and attendees for one session (T2-03)."""

import sqlite3

import config
from conftest import booking_input, make_slot
from features.bookings.booking_service import BookingService


def _sessions_app(app_db, tmp_path, monkeypatch, code):
    from streamlit.testing.v1 import AppTest

    db_path = tmp_path / "sessions-page.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    app_code = f"""
from pathlib import Path
from endpoints.endpoints import Endpoints
from features.auth.auth_service import AuthService
from frontend.pages.sessions_page import SessionsPage
api = Endpoints(Path({str(db_path)!r}))
user = AuthService(api._connection).find_user({code!r})
SessionsPage.render(api, user)
api.close()
"""
    app = AppTest.from_string(app_code, default_timeout=20).run()
    assert not app.exception
    return app


def _fill_session(app_db, users, day):
    """A 3-place session: two active places and one cancelled one."""
    slot_id = make_slot(app_db, day, max_attendees=3)
    service = BookingService(app_db)

    def place(user, **extra):
        return service.create_booking(
            user, booking_input(day, "09:00", "10:00", slot_id=slot_id, reason="Help", **extra)
        )

    place(users["student"])
    place(users["other_student"])
    cancelled = place(users["staff"])
    service.cancel_booking(users["staff"], cancelled.booking_id)
    return slot_id


def _metrics(app):
    return {metric.label: metric.value for metric in app.metric}


def test_staff_see_capacity_and_every_attendee(app_db, users, future_weekday, tmp_path, monkeypatch):
    _fill_session(app_db, users, future_weekday)

    app = _sessions_app(app_db, tmp_path, monkeypatch, "STF000001")

    assert _metrics(app) == {"Places taken": "2", "Places left": "1", "Capacity": "3"}
    table = app.dataframe[0].value
    assert len(table) == 3
    assert list(table["Counts towards capacity"]).count("No (cancelled)") == 1
    assert "Synthetic Student 002 (STU000002)" in list(table["Attendee"])


def test_students_see_only_their_own_place(app_db, users, future_weekday, tmp_path, monkeypatch):
    _fill_session(app_db, users, future_weekday)

    app = _sessions_app(app_db, tmp_path, monkeypatch, "STU000001")

    assert _metrics(app)["Places taken"] == "2"
    assert any("Other attendees are private" in caption.value for caption in app.caption)
    table = app.dataframe[0].value
    assert list(table["Attendee"]) == ["Synthetic Student 001 (STU000001)"]
