"""SpecialAccessMetrics: student demand for special-access resources (FR-25, BR-39)."""

import config
from features.analytics.booking_frame import BookingFrame
from features.analytics.special_access_metrics import COLUMNS, SpecialAccessMetrics
from models.resource import Resource

SUPPRESSED = config.SUPPRESSED_LABEL


def _resource(resource_id: int, name: str, department: str | None) -> Resource:
    return Resource(
        resource_id, name, "Computer Lab", department, 20, "08:00", "20:00", True, True, True
    )


RESOURCES = [
    _resource(1, "Biology Lab 1", "Biology labs"),
    _resource(2, "Biology Lab 2", "Biology labs"),
    _resource(3, "Study Room 1", None),
]


def _rows(resource_id: int, count: int, status: str = "Booked", role: str = "Student") -> list[dict]:
    return [{
        "booking_date": "2025-09-01", "start_time": "10:00", "end_time": "11:00",
        "status": status, "resource_id": resource_id, "resource_name": f"R{resource_id}",
        "resource_type": "Computer Lab", "department": None, "attendee_role": role, "course": None,
    }] * count


def _frame(*parts: list[dict]):
    return BookingFrame.bookings_frame([row for part in parts for row in part])


def test_bookings_per_listed_student_highest_first():
    frame = _frame(_rows(1, 10), _rows(2, 30))

    table = SpecialAccessMetrics.demand(frame, RESOURCES, {"Biology labs": 10})

    assert list(table.columns) == COLUMNS
    assert table["resource_name"].tolist() == ["Biology Lab 2", "Biology Lab 1"]
    assert table.loc[0, "bookings_per_student"] == 3.0
    assert table.loc[1, "eligible_students"] == 10


def test_only_active_student_bookings_count():
    frame = _frame(
        _rows(1, 5),
        _rows(1, 4, status="Cancelled"),
        _rows(1, 6, role="Staff"),
        _rows(1, 2, status="No-show"),
    )

    table = SpecialAccessMetrics.demand(frame, RESOURCES, {"Biology labs": 5})

    assert table.set_index("resource_name").loc["Biology Lab 1", "student_bookings"] == 7


def test_special_resources_without_bookings_show_zero_and_others_are_left_out():
    table = SpecialAccessMetrics.demand(
        _frame(_rows(1, 5), _rows(3, 9)), RESOURCES, {"Biology labs": 5}
    )

    assert set(table["resource_name"]) == {"Biology Lab 1", "Biology Lab 2"}
    assert table.set_index("resource_name").loc["Biology Lab 2", "student_bookings"] == 0


def test_small_lists_still_show_their_real_figures():
    table = SpecialAccessMetrics.demand(_frame(_rows(1, 12)), RESOURCES, {"Biology labs": 3})

    row = table.set_index("resource_name").loc["Biology Lab 1"]
    assert row["eligible_students"] == 3 and row["bookings_per_student"] == 4.0
    assert SUPPRESSED not in table.values


def test_a_department_with_no_listed_students_has_zero_per_student():
    table = SpecialAccessMetrics.demand(_frame(_rows(1, 2)), RESOURCES, {"Biology labs": 0})

    assert (table["bookings_per_student"] == 0).all()


def test_no_special_departments_gives_an_empty_table_with_columns():
    table = SpecialAccessMetrics.demand(_frame(_rows(1, 5)), RESOURCES, {})

    assert table.empty and list(table.columns) == COLUMNS


def test_students_by_department_most_first_including_small_lists():
    table = SpecialAccessMetrics.students_by_department(
        {"Biology labs": 3, "Chemistry": 40, "Physics": 12}
    )

    assert table["department"].tolist() == ["Chemistry", "Physics", "Biology labs"]
    assert table["eligible_students"].tolist() == [40, 12, 3]


def test_students_by_department_is_empty_without_lists():
    assert SpecialAccessMetrics.students_by_department({}).empty
