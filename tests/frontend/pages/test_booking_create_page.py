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
from frontend.pages.booking_create_page import BookingCreatePage
api = Endpoints(Path({str(db_path)!r}))
from features.auth.auth_service import AuthService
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
    assert any("has booked times" in w.value for w in app.warning)
    assert "10:00" not in app.selectbox(key="create_start").options
