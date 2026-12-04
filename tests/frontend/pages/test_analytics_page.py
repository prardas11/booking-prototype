from datetime import date, timedelta

from conftest import authenticated_page_app
from repositories.booking_repository import BookingRepository


def test_manager_analytics_renders_report_charts_and_tables(
    app_db, users, disk_db
):
    BookingRepository(app_db).insert_booking(
        user_id=users["student"].user_id,
        resource_id=1,
        booking_date=(date.today() - timedelta(days=2)).isoformat(),
        start_time="10:00",
        end_time="11:00",
        reason="Study",
        booking_code="990001",
    )
    app_db.commit()
    app = authenticated_page_app(
        disk_db(), "analytics_page", "AnalyticsPage", "MGR000001"
    ).run()

    assert not app.exception, [error.value for error in app.exception]
    assert len(app.tabs) == 4


def test_analytics_page_rejects_student(app_db, disk_db):
    app = authenticated_page_app(
        disk_db(), "analytics_page", "AnalyticsPage", "STU000001"
    ).run()

    assert not app.exception
    assert any("Learning Resources Manager only" in error.value for error in app.error)
