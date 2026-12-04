import sqlite3
from datetime import date

import config
from conftest import authenticated_page_app
from features.bookings.booking_service import BookingService
from models.booking_requests import BookingInput
from features.retention.retention_service import RetentionService
from repositories.booking_repository import BookingRepository


def _prepare(app_db, users, tmp_path, monkeypatch):
    BookingRepository(app_db).insert_booking(
        user_id=users["student"].user_id,
        resource_id=1,
        booking_date="2025-09-10",
        start_time="10:00",
        end_time="11:00",
        reason="Study",
        booking_code="100001",
    )
    app_db.commit()
    RetentionService(app_db).issue_notices(date(2026, 12, 1))
    db_path = tmp_path / "home.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    return db_path


_APP = """
from pathlib import Path
from endpoints.endpoints import Endpoints
from features.auth.auth_service import AuthService
from frontend.pages.home_page import HomePage
api = Endpoints(Path({db_path!r}))
user = AuthService(api._connection).find_user({code!r})
HomePage._render_retention_notice(api, user)
"""

_HOME_SETUP = """
import streamlit as st
st.session_state["_pages"] = {
    "create": "create",
    "search": "search",
    "manage": "manage",
    "analytics": "analytics",
    "reports": "reports",
}
"""


def test_notice_offers_agree_and_opt_out_and_records_the_reply(
    app_db, users, tmp_path, monkeypatch
):
    from streamlit.testing.v1 import AppTest

    db_path = _prepare(app_db, users, tmp_path, monkeypatch)
    app = AppTest.from_string(
        _APP.format(db_path=str(db_path), code="STU000001"), default_timeout=10
    ).run()
    assert not app.exception
    assert [b.label for b in app.button] == [
        "Agree to deletion",
        "Opt out: keep my bookings, masked",
    ]

    app.button(key="retention_opt_out").click().run()
    assert not app.exception
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT response FROM retention_notice").fetchone()[0] == "Opt out"


def test_no_notice_means_nothing_is_shown(app_db, users, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    db_path = _prepare(app_db, users, tmp_path, monkeypatch)
    app = AppTest.from_string(
        _APP.format(db_path=str(db_path), code="STU000002"), default_timeout=10
    ).run()
    assert not app.exception
    assert len(app.button) == 0


def test_student_home_shows_upcoming_booking_and_catalogue(
    app_db, users, future_weekday, disk_db
):
    BookingService(app_db).create_booking(
        users["student"],
        BookingInput(
            resource_id=1,
            booking_date=future_weekday,
            start_time="10:00",
            end_time="11:00",
            reason="Study",
        ),
    )
    app = authenticated_page_app(
        disk_db(), "home_page", "HomePage", "STU000001", _HOME_SETUP
    ).run()

    assert not app.exception, [error.value for error in app.exception]
    assert any("Your upcoming bookings" in item.value for item in app.html)
    assert any(button.label == "Edit" for button in app.button)


def test_manager_home_shows_analytics_snapshot(app_db, disk_db):
    app = authenticated_page_app(
        disk_db(), "home_page", "HomePage", "MGR000001", _HOME_SETUP
    ).run()

    assert not app.exception, [error.value for error in app.exception]
    assert any("Most booked resources" in item.value for item in app.html)
