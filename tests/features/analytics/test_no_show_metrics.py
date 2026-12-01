"""NoShowMetrics: no-show rate by resource type, department and course (FR-23, BR-37)."""

from datetime import date

import config
from features.analytics.booking_frame import BookingFrame
from features.analytics.no_show_metrics import NoShowMetrics

TODAY = date(2025, 10, 1)
SUPPRESSED = config.SUPPRESSED_LABEL


def _rows(
    department: str, statuses: dict[str, int], day: str = "2025-09-01", role: str = "Student"
) -> list[dict]:
    rows = []
    for status, count in statuses.items():
        rows += [{
            "booking_date": day, "start_time": "10:00", "end_time": "11:00", "status": status,
            "resource_id": 1, "resource_name": "Room 1", "resource_type": "Study Room",
            "department": department, "attendee_role": role, "course": None,
        }] * count
    return rows


def _frame(*parts: list[dict]):
    return BookingFrame.bookings_frame([row for part in parts for row in part])


def test_rate_is_no_shows_over_bookings_with_attendance_recorded():
    frame = _frame(_rows("Engineering", {"Attended": 6, "No-show": 2, "Booked": 1, "Cancelled": 1}))

    table = NoShowMetrics.rates_by_group(frame, "department", TODAY)

    assert table.set_index("department").loc["Engineering"].to_dict() == {
        "recorded": 8, "no_shows": 2, "not_recorded": 1, "no_show_rate": 0.25,
    }


def test_staff_bookings_are_left_out():
    frame = _frame(
        _rows("Engineering", {"Attended": 5}),
        _rows("Engineering", {"No-show": 5}, role="Staff"),
    )

    table = NoShowMetrics.rates_by_group(frame, "department", TODAY)

    assert table.loc[0, "recorded"] == 5
    assert table.loc[0, "no_show_rate"] == 0
    assert NoShowMetrics.overall_rate(frame, TODAY) == 0


def test_future_bookings_are_not_counted():
    frame = _frame(
        _rows("Engineering", {"Attended": 5}),
        _rows("Engineering", {"Booked": 3}, day="2025-10-15"),  # after TODAY
    )

    row = NoShowMetrics.rates_by_group(frame, "department", TODAY).iloc[0]

    assert row["not_recorded"] == 0


def test_groups_with_fewer_than_five_recorded_bookings_are_suppressed():
    frame = _frame(_rows("Arts", {"Attended": 1, "No-show": 2, "Booked": 9}))

    row = NoShowMetrics.rates_by_group(frame, "department", TODAY).iloc[0]

    assert set(row.drop("department")) == {SUPPRESSED}


def test_reference_groups_with_no_bookings_show_suppressed_not_zero():
    frame = _frame(_rows("Engineering", {"Attended": 5}))

    table = NoShowMetrics.rates_by_group(frame, "department", TODAY, ["Engineering", "Law"])

    assert (table.set_index("department").loc["Law"] == SUPPRESSED).all()


def test_highest_rate_first_and_suppressed_groups_last():
    frame = _frame(
        _rows("A", {"Attended": 4, "No-show": 1}),   # 20%
        _rows("B", {"Attended": 3, "No-show": 2}),   # 40%
        _rows("C", {"No-show": 2}),                  # suppressed
    )

    table = NoShowMetrics.rates_by_group(frame, "department", TODAY)

    assert table["department"].tolist() == ["B", "A", "C"]


def test_overall_rate_uses_recorded_past_bookings_only():
    frame = _frame(
        _rows("A", {"Attended": 3, "No-show": 1, "Booked": 4, "Cancelled": 2}),
        _rows("A", {"Booked": 5}, day="2025-10-15"),
    )

    assert NoShowMetrics.overall_rate(frame, TODAY) == 0.25


def test_overall_rate_is_zero_without_recorded_bookings():
    assert NoShowMetrics.overall_rate(_frame(_rows("A", {"Booked": 3})), TODAY) == 0.0
