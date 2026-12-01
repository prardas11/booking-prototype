import sqlite3
import config
from features.bookings.booking_service import BookingService
from features.suggestions.suggestion_service import SuggestionService
from models.booking_requests import BookingInput
from repositories.database import Database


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


def test_cancel_dialog_uses_a_fresh_connection(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    from streamlit.testing.v1 import AppTest

    booking = _booking(app_db, users, future_weekday)
    db_path = tmp_path / "dialog.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)

    app_code = f"""
from pathlib import Path
from features.auth.auth_service import AuthService
from frontend.pages.booking_manage_page import BookingManagePage
from repositories.database import Database
connection = Database(Path({str(db_path)!r})).connect()
user = AuthService(connection).find_user("STU000001")
connection.close()
BookingManagePage._cancel_dialog(user, {booking.booking_id})
"""
    app = AppTest.from_string(app_code, default_timeout=10).run()
    assert not app.exception
    assert "Yes, cancel booking" in [button.label for button in app.button]

    app.button[0].click().run()
    assert not app.exception

    connection = Database(db_path).connect()
    try:
        cancelled = SuggestionService(connection).get_booking(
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

    booking = _booking(app_db, users, future_weekday)
    BookingService(app_db).cancel_booking(users["student"], booking.booking_id)
    db_path = tmp_path / "delete-dialog.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)

    app_code = f"""
from pathlib import Path
from features.auth.auth_service import AuthService
from frontend.pages.booking_manage_page import BookingManagePage
from repositories.database import Database
connection = Database(Path({str(db_path)!r})).connect()
user = AuthService(connection).find_user("STF000001")
connection.close()
BookingManagePage._delete_dialog(user, {booking.booking_id})
"""
    app = AppTest.from_string(app_code, default_timeout=10).run()
    assert not app.exception
    assert "Delete booking" in [button.label for button in app.button]

    app.button[0].click().run()
    assert not app.exception

    connection = Database(db_path).connect()
    try:
        assert (
            SuggestionService(connection).get_booking(
                users["staff"],
                booking.booking_id,
            )
            is None
        )
    finally:
        connection.close()


def test_manage_page_renders_for_each_role(app_db, users, future_weekday, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    _booking(app_db, users, future_weekday)
    db_path = tmp_path / "manage.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)

    for code in ("STU000001", "STF000001", "MGR000001"):
        app_code = f"""
from pathlib import Path
from endpoints.endpoints import Endpoints
from frontend.pages.booking_manage_page import BookingManagePage
api = Endpoints(Path({str(db_path)!r}))
from features.auth.auth_service import AuthService
user = AuthService(api._connection).find_user({code!r})
BookingManagePage.render(api, user)
api.close()
"""
        app = AppTest.from_string(app_code, default_timeout=20).run()
        assert not app.exception, (code, [e.value for e in app.exception])
