import sqlite3
from datetime import date, timedelta
from unittest.mock import Mock

import config
from conftest import authenticated_page_app
from features.bookings.booking_service import BookingService
from features.suggestions.suggestion_service import SuggestionService
from frontend.pages import booking_manage_page as manage_page_module
from models.booking_requests import BookingInput
from repositories.database import Database
from repositories.booking_repository import BookingRepository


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
from features.auth.auth_service import AuthService
from frontend.pages.booking_manage_page import BookingManagePage
api = Endpoints(Path({str(db_path)!r}))
user = AuthService(api._connection).find_user({code!r})
BookingManagePage.render(api, user)
api.close()
"""
        app = AppTest.from_string(app_code, default_timeout=20).run()
        assert not app.exception, (code, [e.value for e in app.exception])


def test_session_place_shows_the_session_panel(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    """Opening a session place also shows that session's places and attendees (T2-03)."""
    from streamlit.testing.v1 import AppTest

    from conftest import booking_input, make_slot

    slot_id = make_slot(app_db, future_weekday, max_attendees=2)
    place = BookingService(app_db).create_booking(
        users["student"],
        booking_input(future_weekday, "09:00", "10:00", slot_id=slot_id, reason="Help"),
    )
    db_path = tmp_path / "manage-session.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)

    app_code = f"""
from pathlib import Path
from endpoints.endpoints import Endpoints
from features.auth.auth_service import AuthService
from frontend.pages.booking_manage_page import BookingManagePage
api = Endpoints(Path({str(db_path)!r}))
user = AuthService(api._connection).find_user("STU000001")
BookingManagePage.render(api, user)
api.close()
"""
    app = AppTest.from_string(app_code, default_timeout=20)
    app.session_state["selected_booking_id"] = place.booking_id
    app.run()

    assert not app.exception
    assert "Session places and attendees" in [expander.label for expander in app.expander]
    assert {metric.label: metric.value for metric in app.metric}["Places left"] == "1"


def test_student_can_edit_an_active_booking_reason(
    app_db, users, future_weekday, tmp_path
):
    booking = _booking(app_db, users, future_weekday)
    db_path = tmp_path / "edit-booking.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    setup_code = f"""
import streamlit as st
if "selected_booking_id" not in st.session_state:
    st.session_state["selected_booking_id"] = {booking.booking_id}
"""
    app = authenticated_page_app(
        db_path,
        "booking_manage_page",
        "BookingManagePage",
        "STU000001",
        setup_code,
    ).run()
    assert not app.exception, [error.value for error in app.exception]

    app.button(key=f"modify_selected_{booking.booking_id}").click().run()
    app.text_area[0].set_value("Revised study session")
    next(button for button in app.button if button.label == "Save changes").click().run()

    assert not app.exception, [error.value for error in app.exception]
    with sqlite3.connect(db_path) as connection:
        reason = connection.execute(
            "SELECT booking_reason FROM bookings WHERE booking_id = ?",
            (booking.booking_id,),
        ).fetchone()[0]
    assert reason == "Revised study session"


def test_student_can_change_session_place_reason_but_not_its_schedule(
    app_db, users, future_weekday, tmp_path
):
    from conftest import booking_input, make_slot

    slot_id = make_slot(app_db, future_weekday)
    booking = BookingService(app_db).create_booking(
        users["student"],
        booking_input(
            future_weekday,
            "09:00",
            "10:00",
            slot_id=slot_id,
            reason="Original reason",
        ),
    )
    db_path = tmp_path / "edit-session-place.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    setup_code = f"""
import streamlit as st
if "selected_booking_id" not in st.session_state:
    st.session_state["selected_booking_id"] = {booking.booking_id}
    st.session_state["selected_booking_mode"] = "modify"
"""
    app = authenticated_page_app(
        db_path,
        "booking_manage_page",
        "BookingManagePage",
        "STU000001",
        setup_code,
    ).run()
    assert not app.exception, [error.value for error in app.exception]
    assert any("session places follow the session timetable" in item.value for item in app.caption)

    app.text_area[0].set_value("Changed session reason")
    next(button for button in app.button if button.label == "Save changes").click().run()

    assert not app.exception, [error.value for error in app.exception]
    connection = Database(db_path).connect()
    try:
        updated = SuggestionService(connection).get_booking(users["student"], booking.booking_id)
        assert updated is not None
        assert updated.reason == "Changed session reason"
    finally:
        connection.close()


def test_invalid_booking_edit_shows_validation_error(
    app_db, users, future_weekday, tmp_path
):
    booking = _booking(app_db, users, future_weekday)
    db_path = tmp_path / "invalid-edit.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    setup_code = f"""
import streamlit as st
if "selected_booking_id" not in st.session_state:
    st.session_state["selected_booking_id"] = {booking.booking_id}
    st.session_state["selected_booking_mode"] = "modify"
"""
    app = authenticated_page_app(
        db_path,
        "booking_manage_page",
        "BookingManagePage",
        "STU000001",
        setup_code,
    ).run()
    app.text_area[0].set_value("")
    next(button for button in app.button if button.label == "Save changes").click().run()

    assert not app.exception, [error.value for error in app.exception]
    assert any("Enter a reason for the booking" in error.value for error in app.error)


def test_student_selected_booking_shows_edit_and_cancel_actions(
    app_db, users, future_weekday, tmp_path
):
    booking = _booking(app_db, users, future_weekday)
    db_path = tmp_path / "selected-booking.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    app = authenticated_page_app(
        db_path,
        "booking_manage_page",
        "BookingManagePage",
        "STU000001",
    )
    app.session_state["selected_booking_id"] = booking.booking_id
    app.run()

    assert not app.exception, [error.value for error in app.exception]
    assert any(button.label == "EDIT booking" for button in app.button)
    assert any(button.label == "Cancel booking" for button in app.button)
    app.button(key="back_to_booking_lists").click().run()
    assert not app.exception, [error.value for error in app.exception]
    assert "selected_booking_id" not in app.session_state


def test_staff_can_open_booking_by_id(app_db, users, future_weekday, tmp_path, monkeypatch):
    from frontend.ui import Ui

    booking = _booking(app_db, users, future_weekday)
    db_path = tmp_path / "lookup-booking.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    setup_code = f"""
import streamlit as st
st.session_state["manage_booking_lookup"] = {booking.booking_id}
"""
    navigate = Mock()
    monkeypatch.setattr(Ui, "navigate_to_booking", navigate)
    app = authenticated_page_app(
        db_path,
        "booking_manage_page",
        "BookingManagePage",
        "STF000001",
        setup_code,
    ).run()

    assert not app.exception, [error.value for error in app.exception]
    app.button(key="open_booking_lookup").click().run()
    assert not app.exception, [error.value for error in app.exception]
    navigate.assert_called_once_with(
        booking.booking_id,
        mode="view",
        tab="Active bookings",
    )


def test_manage_page_shows_empty_states(app_db, disk_db):
    app = authenticated_page_app(
        disk_db(), "booking_manage_page", "BookingManagePage", "STF000001"
    ).run()

    assert not app.exception
    messages = [item.value for item in app.caption]
    assert "No active bookings." in messages
    assert messages.count("No bookings in this section.") == 2


def test_cancel_and_delete_requests_store_pending_booking_ids(
    monkeypatch, app_db, users, future_weekday
):
    booking = _booking(app_db, users, future_weekday)
    for request, key in (
        (manage_page_module.BookingManagePage._request_cancel, "pending_cancel_booking_id"),
        (manage_page_module.BookingManagePage._request_delete, "pending_delete_booking_id"),
    ):
        state = {}
        rerun = Mock()
        monkeypatch.setattr(manage_page_module.st, "session_state", state)
        monkeypatch.setattr(manage_page_module.st, "rerun", rerun)

        request(booking)

        assert state[key] == booking.booking_id
        rerun.assert_called_once_with()


def test_staff_history_cards_record_attendance_and_offer_delete(
    app_db, users, future_weekday, tmp_path
):
    BookingService(app_db).create_booking(
        users["student"],
        BookingInput(
            resource_id=1,
            booking_date=future_weekday,
            start_time="10:00",
            end_time="11:00",
            reason="Active study",
        ),
    )
    cancelled = _booking(app_db, users, future_weekday, start="12:00")
    BookingService(app_db).cancel_booking(users["student"], cancelled.booking_id)
    past_id = BookingRepository(app_db).insert_booking(
        user_id=users["student"].user_id,
        resource_id=1,
        booking_date=(date.today() - timedelta(days=1)).isoformat(),
        start_time="09:00",
        end_time="10:00",
        reason="Past study",
        booking_code="940001",
    )
    app_db.commit()
    db_path = tmp_path / "history-bookings.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)

    app = authenticated_page_app(
        db_path,
        "booking_manage_page",
        "BookingManagePage",
        "STF000001",
        'import streamlit as st\nst.session_state["manage_default_tab"] = "Past bookings"',
    ).run()

    assert not app.exception, [error.value for error in app.exception]
    assert any(button.label == "Delete cancelled booking" for button in app.button)
    app.button(key=f"save_att_{past_id}").click().run()

    assert not app.exception, [error.value for error in app.exception]
    connection = Database(db_path).connect()
    try:
        past = SuggestionService(connection).get_booking(users["staff"], past_id)
        assert past is not None
        assert past.status == "Attended"
    finally:
        connection.close()


def test_moving_a_booking_to_a_closed_day_says_why(app_db, users, future_weekday, tmp_path):
    from conftest import close_resource

    booking = _booking(app_db, users, future_weekday)
    closed_day = future_weekday + timedelta(days=7)
    close_resource(app_db, 1, closed_day, "Maintenance")
    db_path = tmp_path / "edit-closed.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    setup_code = f"""
import streamlit as st
if "selected_booking_id" not in st.session_state:
    st.session_state["selected_booking_id"] = {booking.booking_id}
    st.session_state["selected_booking_mode"] = "modify"
"""
    app = authenticated_page_app(
        db_path, "booking_manage_page", "BookingManagePage", "STU000001", setup_code
    ).run()
    app.date_input[0].set_value(closed_day)
    next(button for button in app.button if button.label == "Save changes").click().run()

    assert not app.exception, [error.value for error in app.exception]
    assert any("is closed on" in e.value and "(Maintenance)" in e.value for e in app.error)
    connection = Database(db_path).connect()
    try:
        unchanged = SuggestionService(connection).get_booking(users["student"], booking.booking_id)
        assert unchanged.booking_date == future_weekday.isoformat()
    finally:
        connection.close()
