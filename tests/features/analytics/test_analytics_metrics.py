from datetime import date

import pytest
import config
from features.analytics.analytics_service import AnalyticsService
from features.analytics.booking_frame import BookingFrame
from features.analytics.privacy_filter import PrivacyFilter
from features.analytics.usage_metrics import UsageMetrics
from features.analytics.utilisation_metrics import UtilisationMetrics
from models.date_range import DateRange
from models.errors import PermissionDenied
from models.resource import Resource
from repositories.booking_repository import BookingRepository


WEEK = DateRange(date(2025, 9, 1), date(2025, 9, 7))  # Monday to Sunday


def _row(
    day="2025-09-01",
    start="10:00",
    end="11:00",
    status="Booked",
    resource_id=1,
    department="Engineering",
    course="Engineering Design",
):
    return {
        "booking_date": day,
        "start_time": start,
        "end_time": end,
        "status": status,
        "resource_id": resource_id,
        "resource_name": f"Room {resource_id}",
        "resource_type": "Study Room",
        "department": department,
        "course": course,
    }


def _resource(resource_id=1, weekend_open=True):
    return Resource(
        resource_id,
        f"Room {resource_id}",
        "Study Room",
        "Engineering",
        4,
        "08:00",
        "20:00",
        True,
        weekend_open,
        True,
    )


def test_summary_and_cancellation_rate():
    frame = BookingFrame.bookings_frame(
        [_row(), _row(status="Cancelled"), _row(status="Attended"), _row(status="No-show")]
    )
    s = UsageMetrics.summary(frame)
    assert s == {
        "total_bookings": 4,
        "active_bookings": 3,
        "cancelled_bookings": 1,
        "cancellation_rate": 0.25,
    }
    table = UsageMetrics.cancellation_summary(frame)
    assert table.iloc[0]["cancellation_rate"] == 0.25


def test_utilisation_counts_shared_session_time_once_and_flags_underused():
    rows = [
        _row(start="09:00", end="10:00"),
        _row(start="09:00", end="10:00"),  # second attendee of the same session
        _row(start="09:30", end="11:00"),  # overlaps: union is 09:00-11:00
        _row(start="12:00", end="13:00", status="Cancelled"),  # not active
    ]
    frame = BookingFrame.bookings_frame(rows)
    table = UtilisationMetrics.resource_utilisation(
        frame, [_resource(1), _resource(2, weekend_open=False)], WEEK
    )
    room1 = table.set_index("resource_name").loc["Room 1"]
    assert room1["booked_minutes"] == 120
    assert room1["available_minutes"] == 7 * 720
    assert room1["utilisation"] == pytest.approx(120 / (7 * 720))
    assert bool(room1["underused"]) is True
    room2 = table.set_index("resource_name").loc["Room 2"]
    assert room2["available_minutes"] == 5 * 720  # weekdays only


def test_closures_reduce_available_minutes():
    closures = [("2025-09-02", None), ("2025-09-03", 1), ("2025-09-04", 2)]
    assert UtilisationMetrics.available_minutes(_resource(1), WEEK, closures) == 5 * 720


def test_small_groups_are_suppressed_not_zero():
    rows = [_row(department="Engineering") for _ in range(6)] + [
        _row(department="Arts", course="History")
    ] * 2
    rows.append(_row(department="Engineering", status="Cancelled"))
    frame = BookingFrame.bookings_frame(rows)
    table = PrivacyFilter.privacy_safe_group_summary(frame, "department").set_index("department")
    assert table.loc["Engineering", "total_bookings"] == 7
    assert table.loc["Engineering", "active_bookings"] == 6
    assert table.loc["Engineering", "cancelled_bookings"] == config.SUPPRESSED_LABEL
    assert (table.loc["Arts"] == config.SUPPRESSED_LABEL).all()
    assert 0 not in table.values


def test_trends_use_monday_weeks_and_flag_pressure():
    rows = []
    for week_start, count in (
        ("2025-09-01", 4),
        ("2025-09-08", 4),
        ("2025-09-15", 4),
        ("2025-09-22", 10),
    ):
        rows += [_row(day=week_start)] * count
    rows.append(_row(day="2025-09-07"))  # Sunday belongs to the week of 1 September
    weeks = UtilisationMetrics.pressure_weeks(BookingFrame.bookings_frame(rows))
    assert weeks["week_start"].dt.day_name().eq("Monday").all()
    assert weeks["active_bookings"].tolist() == [5, 4, 4, 10]
    assert weeks["pressure_week"].tolist() == [False, False, False, True]


def test_pressure_weeks_include_empty_calendar_weeks_in_median():
    rows = [_row(day="2025-09-01"), _row(day="2025-09-15")]
    period = DateRange(date(2025, 9, 1), date(2025, 9, 21))

    weeks = UtilisationMetrics.pressure_weeks(BookingFrame.bookings_frame(rows), period)

    assert weeks["week_start"].dt.strftime("%Y-%m-%d").tolist() == [
        "2025-09-01",
        "2025-09-08",
        "2025-09-15",
    ]
    assert weeks["active_bookings"].tolist() == [1, 0, 1]


def test_zero_booking_reference_group_is_suppressed():
    frame = BookingFrame.bookings_frame([_row(department="Engineering")])

    table = PrivacyFilter.privacy_safe_group_summary(
        frame, "department", groups=["Engineering", "Arts", "History"]
    ).set_index("department")

    assert (table.loc["Arts"] == config.SUPPRESSED_LABEL).all()
    assert (table.loc["History"] == config.SUPPRESSED_LABEL).all()


def test_reference_groups_remain_sorted_by_active_bookings():
    rows = [_row(department="Engineering")] + [_row(department="Arts") for _ in range(2)]
    frame = BookingFrame.bookings_frame(rows)

    table = PrivacyFilter.privacy_safe_group_summary(
        frame, "department", groups=["Engineering", "Arts"]
    )

    assert table["department"].tolist() == ["Arts", "Engineering"]


def test_busiest_days_and_hours():
    frame = BookingFrame.bookings_frame(
        [_row(day="2025-09-02", start="13:00", end="14:00")] * 3 + [_row()]
    )
    days = UsageMetrics.busiest_days(frame).set_index("weekday")["active_bookings"]
    assert days["Tuesday"] == 3 and days["Monday"] == 1 and days["Sunday"] == 0
    hours = UsageMetrics.busiest_hours(frame).set_index("time")["active_bookings"]
    assert hours["13:00"] == 3 and hours["10:00"] == 1 and len(hours) == 12


def test_report_requires_manager_and_exports_no_identifiers(app_db, users):
    for role in ("student", "staff"):
        with pytest.raises(PermissionDenied):
            AnalyticsService(app_db).build_report(users[role], WEEK)

    BookingRepository(app_db).insert_booking(
        user_id=1,
        resource_id=1,
        booking_date="2025-09-01",
        start_time="10:00",
        end_time="11:00",
        reason="Study",
        booking_code="100004",
    )
    app_db.commit()
    report = AnalyticsService(app_db).build_report(users["manager"], WEEK)
    assert report.summary["total_bookings"] == 1
    with pytest.raises(PermissionDenied):
        AnalyticsService.export_tables(report, users["staff"])
    for table in AnalyticsService.export_tables(report, users["manager"]).values():
        text = table.to_csv()
        assert "STU" not in text and "Synthetic" not in text


def test_empty_period_produces_empty_tables():
    frame = BookingFrame.bookings_frame([])
    assert UsageMetrics.summary(frame)["cancellation_rate"] == 0.0
    assert UsageMetrics.booking_trends(frame).empty
    assert UtilisationMetrics.pressure_weeks(frame).empty
