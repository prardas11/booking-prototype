"""ResourceAvailabilityPage: Staff close a resource and see the bookings it affects (T2-05)."""

import sqlite3

import config
from conftest import booking_input
from features.bookings.booking_service import BookingService


def _page(app_db, tmp_path, monkeypatch, code):
    from streamlit.testing.v1 import AppTest

    db_path = tmp_path / "availability.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    app_code = f"""
from pathlib import Path
from endpoints.endpoints import Endpoints
from features.auth.auth_service import AuthService
from frontend.pages.resource_availability_page import ResourceAvailabilityPage
api = Endpoints(Path({str(db_path)!r}))
user = AuthService(api._connection).find_user({code!r})
ResourceAvailabilityPage.render(api, user)
api.close()
"""
    app = AppTest.from_string(app_code, default_timeout=20).run()
    assert not app.exception
    return app, db_path


def test_staff_close_a_resource_for_a_day_then_reopen_it(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    BookingService(app_db).create_booking(users["student"], booking_input(future_weekday))
    app, db_path = _page(app_db, tmp_path, monkeypatch, "STF000001")

    box = app.selectbox(key="availability_resource")
    box.select_index(next(i for i, label in enumerate(box.options) if label.startswith("Study Room 1"))).run()
    app.date_input(key="availability_date").set_value(future_weekday).run()
    app.text_input(key="availability_reason").input("Maintenance").run()
    app.button(key="availability_submit").click().run()

    assert not app.exception
    assert any("1 booking is affected" in s.value for s in app.success)
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT resource_id, reason FROM resource_closure").fetchall() == [
            (1, "Maintenance")
        ]
    assert len(app.dataframe[0].value) == 1  # bookings needing attention

    next(b for b in app.button if b.label == "Reopen").click().run()

    assert not app.exception
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM resource_closure").fetchone() == (0,)


def test_students_cannot_use_the_page(app_db, tmp_path, monkeypatch):
    app, _ = _page(app_db, tmp_path, monkeypatch, "STU000001")

    assert any("Only Staff can change resource availability" in e.value for e in app.error)
