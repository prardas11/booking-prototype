import sqlite3

from conftest import authenticated_page_app
from features.resource_access.access_request_service import AccessRequestService
from repositories.resource_repository import ResourceRepository


def _copy_database(connection, path):
    with sqlite3.connect(path) as disk_connection:
        connection.backup(disk_connection)


def test_booking_selector_switches_restricted_lab_to_access_request_ui(
    app_db, users, tmp_path
):
    from streamlit.testing.v1 import AppTest

    ResourceRepository(app_db).insert_special_resource_access(1, users["other_student"].user_id)
    app_db.execute("UPDATE resources SET department_id = NULL WHERE resource_id = 1")
    app_db.commit()
    db_path = tmp_path / "restricted-booking.db"
    _copy_database(app_db, db_path)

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

    assert not app.exception, [error.value for error in app.exception]
    resource_box = app.selectbox(key="create_resource")
    assert {option.split(" · ")[0] for option in resource_box.options} == {
        "Computer Lab 1",
        "Study Room 1",
    }
    assert any(
        "Unavailable — special access required" in option
        for option in resource_box.options
    )
    assert any("Available" in option for option in resource_box.options)

    resource_box.select_index(1).run()
    assert not app.exception, [error.value for error in app.exception]
    assert "Confirm booking" in [button.label for button in app.button]

    app.selectbox(key="create_resource").select_index(0).run()
    assert not app.exception, [error.value for error in app.exception]
    assert "Confirm booking" not in [button.label for button in app.button]
    assert any(
        "unavailable" in message.value.lower()
        for messages in (app.warning, app.caption, app.error)
        for message in messages
    ) or any("Unavailable" in markdown.value for markdown in app.markdown)

    request_button = next(
        button for button in app.button if button.key == "create_access_request_1"
    )
    request_button.click().run()

    assert not app.exception, [error.value for error in app.exception]
    with sqlite3.connect(db_path) as connection:
        assert connection.execute(
            "SELECT status FROM special_resource_access_requests"
        ).fetchone()[0] == "Pending"


def test_staff_access_request_page_approves_and_grants_access(app_db, users, tmp_path):
    from streamlit.testing.v1 import AppTest

    ResourceRepository(app_db).insert_special_resource_access(1, users["other_student"].user_id)
    AccessRequestService(app_db).request_access(users["student"], 1)
    app_db.commit()
    db_path = tmp_path / "review-access.db"
    _copy_database(app_db, db_path)

    app_code = f"""
from pathlib import Path
from endpoints.endpoints import Endpoints
from features.auth.auth_service import AuthService
from frontend.pages.resource_access_page import ResourceAccessPage
api = Endpoints(Path({str(db_path)!r}))
user = AuthService(api._connection).find_user("STF000001")
ResourceAccessPage.render(api, user)
api.close()
"""
    app = AppTest.from_string(app_code, default_timeout=20).run()

    assert not app.exception, [error.value for error in app.exception]
    approve_button = next(button for button in app.button if button.label == "Approve")
    approve_button.click().run()

    assert not app.exception, [error.value for error in app.exception]
    with sqlite3.connect(db_path) as connection:
        assert connection.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM special_resource_access
                WHERE department_id = 1 AND user_id = 1
            )
            """
        ).fetchone()[0] == 1


def test_student_submits_access_request_and_sees_pending_status(
    app_db, users, tmp_path
):
    ResourceRepository(app_db).insert_special_resource_access(1, users["other_student"].user_id)
    app_db.execute("UPDATE resources SET department_id = NULL WHERE resource_id = 1")
    app_db.commit()
    db_path = tmp_path / "student-access-page.db"
    _copy_database(app_db, db_path)
    app = authenticated_page_app(
        db_path, "resource_access_page", "ResourceAccessPage", "STU000001"
    ).run()

    assert not app.exception, [error.value for error in app.exception]
    request = next(button for button in app.button if button.label == "Request access")
    request.click().run()

    assert not app.exception, [error.value for error in app.exception]
    assert any(button.label == "Request pending" for button in app.button)
    with sqlite3.connect(db_path) as connection:
        assert connection.execute(
            "SELECT status FROM special_resource_access_requests"
        ).fetchone()[0] == "Pending"


def test_student_access_page_reports_no_requests_when_all_resources_are_available(
    app_db, tmp_path
):
    db_path = tmp_path / "available-access.db"
    _copy_database(app_db, db_path)
    app = authenticated_page_app(
        db_path, "resource_access_page", "ResourceAccessPage", "STU000001"
    ).run()

    assert not app.exception, [error.value for error in app.exception]
    assert any(
        "access to all special-resource departments" in item.value
        for item in app.caption
    )
