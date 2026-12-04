from conftest import authenticated_page_app


def _render_bookings(app_db, disk_db, code):
    db_path = disk_db()
    setup_code = """
import streamlit as st
st.session_state["_pages"] = {
    "search": "search",
    "create": "create",
    "access_requests": "access_requests",
    "sessions": "sessions",
    "manage": "manage",
}
"""
    return authenticated_page_app(
        db_path,
        "bookings_page",
        "BookingsPage",
        code,
        setup_code,
        render_with_api=False,
    ).run()


def test_student_booking_hub_offers_create_and_access_request(app_db, disk_db):
    app = _render_bookings(app_db, disk_db, "STU000001")

    assert not app.exception
    labels = [button.label for button in app.button]
    assert "Open New booking" in labels
    assert "Open Request lab access" in labels
    assert "Open Manage a booking" in labels


def test_manager_booking_hub_is_read_only_and_can_review_access(
    app_db, disk_db
):
    app = _render_bookings(app_db, disk_db, "MGR000001")

    assert not app.exception
    labels = [button.label for button in app.button]
    assert "Open Review access requests" in labels
    assert "Open Booking details" in labels
    assert "Open New booking" not in labels
