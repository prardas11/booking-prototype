"""T4-03: privacy checks on every CSV export (BR-07, BR-29, BR-30)."""
import csv
import io
import re
import sqlite3
from dataclasses import dataclass
from datetime import date

import pandas as pd
import pytest

from booking_app.seed import seed_database
from booking_app.services.analytics_service import (
    EXPORT_COLUMNS,
    SUPPRESSED,
    export_csv,
    suppress_small_groups,
)

PERIOD = (date(2025, 9, 1), date(2025, 11, 30))
PERSONAL_COLUMNS = {
    "user_institutional_id",
    "user_display_name",
    "user_email",
    "user_phone",
    "booked_by_name",
    "booked_for_name",
    "approved_by",
}


@dataclass
class FakeUser:
    """Stand-in for the User model until models.py is written."""

    user_type: str


MANAGER = FakeUser("Manager")


@pytest.fixture(scope="module")
def connection(tmp_path_factory):
    db_path = tmp_path_factory.mktemp("exports") / "seeded.db"
    seed_database(db_path, reset=True)
    connection = sqlite3.connect(db_path)
    yield connection
    connection.close()


def read_csv(text):
    return list(csv.DictReader(io.StringIO(text)))


@pytest.mark.parametrize("name", EXPORT_COLUMNS)
def test_allow_list_has_no_ids_or_personal_fields(name):
    columns = EXPORT_COLUMNS[name]
    assert not [c for c in columns if c.endswith("_id")]
    assert not PERSONAL_COLUMNS & set(columns)


@pytest.mark.parametrize("name", EXPORT_COLUMNS)
def test_csv_header_is_exactly_the_allow_list(connection, name):
    text = export_csv(MANAGER, connection, name, *PERIOD)

    assert text.splitlines()[0].split(",") == EXPORT_COLUMNS[name]


@pytest.mark.parametrize("name", EXPORT_COLUMNS)
def test_csv_contains_no_ids_names_or_emails(connection, name):
    text = export_csv(MANAGER, connection, name, *PERIOD)

    assert not re.search(r"(STU|STF|MGR)\d{6}", text)  # institutional IDs
    assert "Synthetic" not in text                      # seeded display names
    assert "@" not in text                              # e-mail addresses


def test_zero_and_small_groups_are_suppressed():
    frame = pd.DataFrame(
        {
            "course_name": ["A", "B", "C"],
            "total_bookings": [0, 4, 5],
            "cancelled_count": [0, 1, 2],
        }
    )

    result = suppress_small_groups(frame, "total_bookings", labels=["course_name"])

    assert result["course_name"].tolist() == ["A", "B", "C"]
    assert result["total_bookings"].tolist() == [SUPPRESSED, SUPPRESSED, 5]
    assert result["cancelled_count"].tolist() == [SUPPRESSED, SUPPRESSED, 2]


def test_course_demand_export_never_shows_a_count_below_five(connection):
    rows = read_csv(export_csv(MANAGER, connection, "course_session_demand", *PERIOD))

    assert rows
    for row in rows:
        assert row["total_bookings"] == SUPPRESSED or int(row["total_bookings"]) >= 5


def test_export_covers_only_the_selected_period(connection):
    rows = read_csv(
        export_csv(MANAGER, connection, "booking_summary", date(2025, 10, 1), date(2025, 10, 31))
    )

    assert rows
    assert all("2025-10-01" <= row["booking_date"] <= "2025-10-31" for row in rows)


@pytest.mark.parametrize("user_type", ["Student", "Staff"])
def test_only_the_manager_can_export(connection, user_type):
    with pytest.raises(PermissionError):
        export_csv(FakeUser(user_type), connection, "booking_summary", *PERIOD)
