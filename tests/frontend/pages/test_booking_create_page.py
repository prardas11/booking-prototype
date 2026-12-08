from features.bookings.booking_service import BookingService
from frontend.pages.booking_create_page import BookingCreatePage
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


def test_unowned_busy_intervals_respect_adjacent_owned_bookings():
    assert (
        BookingCreatePage._unowned_intervals([("09:00", "11:00")], [(540, 600), (600, 660)]) == []
    )
    assert BookingCreatePage._unowned_intervals([("09:00", "11:00")], [(540, 600)]) == [
        ("10:00", "11:00")
    ]


def test_create_page_renders_when_the_day_already_has_bookings(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    """The availability list and summary panel render for a day with bookings."""
    import sqlite3

    from streamlit.testing.v1 import AppTest

    import config
    from features.bookings.booking_service import BookingService
    from models.booking_requests import BookingInput

    BookingService(app_db).create_booking(
        users["student"],
        BookingInput(resource_id=1, booking_date=future_weekday, start_time="10:00",
                     end_time="11:00", reason="Study"),
    )
    db_path = tmp_path / "create.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)

    app_code = f"""
from pathlib import Path
from endpoints.endpoints import Endpoints
from features.auth.auth_service import AuthService
from frontend.pages.booking_create_page import BookingCreatePage
api = Endpoints(Path({str(db_path)!r}))
user = AuthService(api._connection).find_user("STU000001")
BookingCreatePage.render(api, user)
api.close()
"""
    app = AppTest.from_string(app_code, default_timeout=20).run()
    resource_box = app.selectbox(key="create_resource")
    index = next(i for i, label in enumerate(resource_box.options) if label.startswith("Study Room 1"))
    resource_box.select_index(index).run()
    app.date_input(key="create_date").set_value(future_weekday).run()

    assert not app.exception, [e.value for e in app.exception]
    assert any("has booked times" in c.value for c in app.caption)
    assert "10:00" not in app.selectbox(key="create_start").options


# ------------------------------------------- session slots (T2-02)


def _session_app(app_db, tmp_path, monkeypatch, code):
    import sqlite3

    from streamlit.testing.v1 import AppTest

    import config

    db_path = tmp_path / "sessions.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    app_code = f"""
from pathlib import Path
from endpoints.endpoints import Endpoints
from features.auth.auth_service import AuthService
from frontend.pages.booking_create_page import BookingCreatePage
api = Endpoints(Path({str(db_path)!r}))
user = AuthService(api._connection).find_user({code!r})
BookingCreatePage.render(api, user)
api.close()
"""
    app = AppTest.from_string(app_code, default_timeout=20).run()
    assert not app.exception
    app.radio(key="create_kind").set_value("Place in a timetabled session").run()
    assert not app.exception
    return app, db_path


def _shown_slot(app) -> str:
    """The label the user sees for the chosen session (the value itself is a slot ID)."""
    box = app.selectbox(key="session_slot")
    return box.options[box.index]


def test_session_mode_shows_slot_details_read_only_and_books_a_place(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    import sqlite3

    from conftest import make_slot

    slot_id = make_slot(app_db, future_weekday, max_attendees=3)
    app, db_path = _session_app(app_db, tmp_path, monkeypatch, "STU000001")

    assert "3 of 3 places left" in _shown_slot(app)
    details = {box.label: box for box in app.text_input}
    assert {"Resource", "Date", "Time", "Places"} <= set(details)
    assert all(details[label].disabled for label in ("Resource", "Date", "Time", "Places"))
    assert details["Resource"].value == "Study Room 1"

    app.button(key="session_submit").click().run()

    assert not app.exception
    assert any("created successfully" in s.value for s in app.success)
    with sqlite3.connect(db_path) as connection:
        assert connection.execute(
            "SELECT slot_id FROM bookings WHERE user_id = 1"
        ).fetchall() == [(slot_id,)]


def test_full_session_is_flagged_and_rejected_with_a_clear_message(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    from conftest import make_slot

    slot_id = make_slot(app_db, future_weekday, max_attendees=1)
    BookingService(app_db).create_booking(
        users["other_student"],
        BookingInput(resource_id=1, booking_date=future_weekday, start_time="09:00",
                     end_time="10:00", reason="Help", slot_id=slot_id),
    )
    app, _ = _session_app(app_db, tmp_path, monkeypatch, "STU000001")

    assert _shown_slot(app).endswith("Full")
    assert any("This session is full" in c.value for c in app.caption)

    app.button(key="session_submit").click().run()

    assert any("That session is full" in e.value for e in app.error)


def test_closed_day_shows_the_closure_and_offers_no_times(
    app_db, users, future_weekday, tmp_path, monkeypatch
):
    """A resource Staff closed that day: say so, rather than refuse at Confirm booking."""
    import sqlite3

    from streamlit.testing.v1 import AppTest

    import config
    from conftest import close_resource

    close_resource(app_db, 1, future_weekday, "Maintenance")
    db_path = tmp_path / "closed.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    app_code = f"""
from pathlib import Path
from endpoints.endpoints import Endpoints
from features.auth.auth_service import AuthService
from frontend.pages.booking_create_page import BookingCreatePage
api = Endpoints(Path({str(db_path)!r}))
user = AuthService(api._connection).find_user("STU000001")
BookingCreatePage.render(api, user)
api.close()
"""
    app = AppTest.from_string(app_code, default_timeout=20).run()
    resource_box = app.selectbox(key="create_resource")
    index = next(i for i, label in enumerate(resource_box.options) if label.startswith("Study Room 1"))
    resource_box.select_index(index).run()
    app.date_input(key="create_date").set_value(future_weekday).run()

    assert not app.exception, [e.value for e in app.exception]
    assert any("is closed on" in e.value and "(Maintenance)" in e.value for e in app.error)
    assert "create_start" not in [box.key for box in app.selectbox]
    assert "Confirm booking" not in [button.label for button in app.button]
