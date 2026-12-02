import re
import sqlite3

from datetime import date, timedelta

from config import CLOSING_TIME, OPENING_TIME, UNDERUSED_THRESHOLD
from repositories import seeder as seeder_module
from repositories.seeder import Seeder


def _counts(connection):
    tables = (
        "department",
        "course",
        "resource_type",
        "locations",
        "resources",
        "session_slot",
        "users",
        "bookings",
        "booking_resource",
    )
    return {
        table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in tables
    }


def _seed_database(path, seed=73):
    Seeder.seed_database(path, seed=seed, reset=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def test_same_seed_generates_identical_counts_and_records(tmp_path):
    first = _seed_database(tmp_path / "first.db")
    second = _seed_database(tmp_path / "second.db")
    try:
        assert (
            _counts(first)
            == _counts(second)
            == {
                "department": 10,
                "course": 8,
                "resource_type": 5,
                "locations": 16,
                "resources": 16,
                "session_slot": 240,
                "users": 200,
                "bookings": 3000,
                "booking_resource": 3000,
            }
        )
        table_ordering = {
            "department": "department_id",
            "course": "course_id",
            "resource_type": "resource_type_id",
            "locations": "location_id",
            "resources": "resource_id",
            "session_slot": "slot_id",
            "users": "user_id",
            "bookings": "booking_id",
            "booking_resource": "booking_id, resource_id",
        }
        for table, ordering in table_ordering.items():
            first_rows = first.execute(f"SELECT * FROM {table} ORDER BY {ordering}").fetchall()
            second_rows = second.execute(f"SELECT * FROM {table} ORDER BY {ordering}").fetchall()
            assert [tuple(row) for row in first_rows] == [tuple(row) for row in second_rows]
        assert (
            first.execute(
                "SELECT COUNT(*) FROM bookings b "
                "JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id "
                "WHERE s.booking_status_text = 'Cancelled'"
            ).fetchone()[0]
            == 300
        )
    finally:
        first.close()
        second.close()


def test_br37_seed_includes_bio_labs_access_and_an_unlisted_student(tmp_path):
    connection = _seed_database(tmp_path / "special-access.db")
    try:
        assert connection.execute(
            """
            SELECT COUNT(*)
            FROM special_resource_access access
            JOIN department department ON department.department_id = access.department_id
            WHERE department.department_name = 'Bio labs'
            """
        ).fetchone()[0] == 30
        assert connection.execute(
            """
            SELECT COUNT(*)
            FROM resources resource
            JOIN department department ON department.department_id = resource.department_id
            WHERE department.department_name = 'Bio labs'
            """
        ).fetchone()[0] == 1
        assert connection.execute(
            """
            SELECT COUNT(*)
            FROM users student
            WHERE student.user_type = 'Student'
              AND NOT EXISTS (
                  SELECT 1
                  FROM special_resource_access access
                  WHERE access.user_id = student.user_id
              )
            """
        ).fetchone()[0] > 0
        assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 3000
        assert connection.execute(
            """
            SELECT COUNT(*)
            FROM bookings booking
            JOIN booking_statuses status
              ON status.booking_status_id = booking.booking_status_id
            WHERE status.booking_status_text = 'Cancelled'
            """
        ).fetchone()[0] == 300
    finally:
        connection.close()


def test_fr23_seeded_study_rooms_are_undepartmentalised_and_labs_are_departmental(tmp_path):
    connection = _seed_database(tmp_path / "departmental-resources.db")
    try:
        study_rooms = connection.execute(
            """
            SELECT department_id
            FROM resources
            WHERE name LIKE 'Study Room%'
            """
        ).fetchall()
        assert len(study_rooms) == 3
        assert all(row["department_id"] is None for row in study_rooms)

        lab_departments = connection.execute(
            """
            SELECT department.department_name
            FROM resources resource
            JOIN department department ON department.department_id = resource.department_id
            WHERE resource.name LIKE 'Computer Lab%'
            ORDER BY resource.name
            """
        ).fetchall()
        assert len(lab_departments) == 3
        assert all(row["department_name"] == "Computing labs" for row in lab_departments)

        special_resource = connection.execute(
            """
            SELECT department.department_name
            FROM resources resource
            JOIN department department ON department.department_id = resource.department_id
            WHERE resource.name = 'Bio Lab 1'
            """
        ).fetchone()
        assert special_resource["department_name"] == "Bio labs"
        assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 3000
        assert connection.execute(
            """
            SELECT COUNT(*)
            FROM bookings booking
            JOIN booking_statuses status
              ON status.booking_status_id = booking.booking_status_id
            WHERE status.booking_status_text = 'Cancelled'
            """
        ).fetchone()[0] == 300
    finally:
        connection.close()


def test_seeded_bookings_have_no_active_conflicts(tmp_path):
    connection = _seed_database(tmp_path / "conflicts.db")
    try:
        conflicts = connection.execute(
            """
            SELECT COUNT(*)
            FROM bookings first
            JOIN booking_resource first_resource
              ON first_resource.booking_id = first.booking_id
            JOIN bookings second
              ON second.booking_date = first.booking_date
             AND second.booking_id > first.booking_id
            JOIN booking_resource second_resource
              ON second_resource.booking_id = second.booking_id
             AND second_resource.resource_id = first_resource.resource_id
            JOIN booking_statuses first_status
              ON first_status.booking_status_id = first.booking_status_id
            JOIN booking_statuses second_status
              ON second_status.booking_status_id = second.booking_status_id
            WHERE first.start_time < second.end_time
              AND first.end_time > second.start_time
              AND first_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
              AND second_status.booking_status_text IN ('Booked', 'Attended', 'No-show')
              AND (
                    first.slot_id IS NULL
                    OR second.slot_id IS NULL
                    OR first.slot_id <> second.slot_id
              )
            """
        ).fetchone()[0]
        assert conflicts == 0
    finally:
        connection.close()


def test_seeded_data_has_peak_and_underused_patterns_within_tolerance(tmp_path):
    connection = _seed_database(tmp_path / "patterns.db")
    try:
        total_bookings = connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
        peak_bookings = connection.execute(
            """
            SELECT COUNT(*)
            FROM bookings
            WHERE CAST(strftime('%w', booking_date) AS INTEGER) BETWEEN 2 AND 4
              AND start_time >= '13:00'
              AND start_time < '17:00'
            """
        ).fetchone()[0]

        assert peak_bookings / total_bookings >= 0.45

        resource_utilisation = connection.execute(
            """
            SELECT r.resource_id,
                   COALESCE(SUM(
                       (CAST(substr(b.end_time, 1, 2) AS INTEGER) * 60
                        + CAST(substr(b.end_time, 4, 2) AS INTEGER))
                       - (CAST(substr(b.start_time, 1, 2) AS INTEGER) * 60
                          + CAST(substr(b.start_time, 4, 2) AS INTEGER))
                   ), 0) AS booked_minutes
            FROM resources r
            LEFT JOIN booking_resource br
              ON br.resource_id = r.resource_id
            LEFT JOIN bookings b
              ON b.booking_id = br.booking_id
             AND b.booking_status_id IN (
                 SELECT booking_status_id FROM booking_statuses
                 WHERE booking_status_text IN ('Booked', 'Attended', 'No-show')
             )
            GROUP BY r.resource_id
            """
        ).fetchall()
        opening_minutes = 84 * (
            int(CLOSING_TIME[:2]) * 60
            + int(CLOSING_TIME[3:])
            - int(OPENING_TIME[:2]) * 60
            - int(OPENING_TIME[3:])
        )
        assert (
            sum(
                row["booked_minutes"] / opening_minutes < UNDERUSED_THRESHOLD
                for row in resource_utilisation
            )
            >= 2
        )
    finally:
        connection.close()


def test_seeded_ids_follow_the_agreed_role_formats(tmp_path):
    connection = _seed_database(tmp_path / "ids.db")
    try:
        ids_by_role = {
            row["user_type"]: [
                row["user_institutional_id"]
                for row in connection.execute(
                    "SELECT user_institutional_id FROM users WHERE user_type = ?",
                    (row["user_type"],),
                )
            ]
            for row in connection.execute("SELECT DISTINCT user_type FROM users")
        }
        assert all(re.fullmatch(r"STU\d{6}", value) for value in ids_by_role["Student"])
        assert all(re.fullmatch(r"STF\d{6}", value) for value in ids_by_role["Staff"])
        assert all(re.fullmatch(r"MGR\d{6}", value) for value in ids_by_role["Manager"])
    finally:
        connection.close()


def test_seeded_users_use_reserved_email_placeholders_without_phone(tmp_path):
    connection = _seed_database(tmp_path / "contacts.db")
    try:
        assert (
            connection.execute(
                """
            SELECT COUNT(*)
            FROM users
            WHERE user_email <> lower(user_institutional_id) || '@example.invalid'
               OR user_phone IS NOT NULL
            """
            ).fetchone()[0]
            == 0
        )
    finally:
        connection.close()


def test_slot_based_bookings_match_session_slots(tmp_path):
    connection = _seed_database(tmp_path / "slots.db")
    try:
        slot_bookings = connection.execute(
            """
            SELECT COUNT(*)
            FROM bookings
            WHERE slot_id IS NOT NULL
            """
        ).fetchone()[0]
        assert slot_bookings > 0

        mismatches = connection.execute(
            """
            SELECT COUNT(*)
            FROM bookings b
            JOIN session_slot s ON s.slot_id = b.slot_id
            WHERE b.booking_date <> s.session_date
               OR b.start_time <> s.start_time
               OR b.end_time <> s.end_time
            """
        ).fetchone()[0]
        assert mismatches == 0
    finally:
        connection.close()


def test_course_behalf_bookings_are_created_by_staff(tmp_path):
    connection = _seed_database(tmp_path / "course-bookings.db")
    try:
        course_bookings = connection.execute(
            """
            SELECT COUNT(*)
            FROM bookings
            WHERE course_id IS NOT NULL
            """
        ).fetchone()[0]
        assert course_bookings > 0

        non_staff = connection.execute(
            """
            SELECT COUNT(*)
            FROM bookings b
            JOIN users u ON u.user_id = b.user_id
            WHERE b.course_id IS NOT NULL
              AND u.user_type <> 'Staff'
            """
        ).fetchone()[0]
        assert non_staff == 0
    finally:
        connection.close()


def test_seeded_slots_have_multiple_attendees_within_capacity(tmp_path):
    connection = _seed_database(tmp_path / "attendees.db")
    try:
        assert (
            connection.execute(
                """
            SELECT COUNT(*)
            FROM (
                SELECT slot_id
                FROM bookings b
                JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
                WHERE b.slot_id IS NOT NULL
                  AND s.booking_status_text IN ('Booked', 'Attended', 'No-show')
                GROUP BY slot_id
                HAVING COUNT(*) > 1
            )
            """
            ).fetchone()[0]
            > 0
        )
        assert (
            connection.execute(
                """
            SELECT COUNT(*)
            FROM session_slot sl
            WHERE (
                SELECT COUNT(*)
                FROM bookings b
                JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
                WHERE b.slot_id = sl.slot_id
                  AND s.booking_status_text IN ('Booked', 'Attended', 'No-show')
            ) > sl.max_attendees
            """
            ).fetchone()[0]
            == 0
        )
    finally:
        connection.close()


def test_seeded_bookings_all_have_a_resource(tmp_path):
    connection = _seed_database(tmp_path / "orphans.db")
    try:
        assert (
            connection.execute("SELECT COUNT(*) FROM bookings_without_resource").fetchone()[0] == 0
        )
    finally:
        connection.close()


def test_course_slots_are_exclusive_and_proxy_bookings_are_staff_made(tmp_path):
    connection = _seed_database(tmp_path / "exclusive.db")
    try:
        shared_course_slots = connection.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT b.slot_id
                FROM bookings b
                JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
                WHERE b.slot_id IS NOT NULL AND s.booking_status_text <> 'Cancelled'
                GROUP BY b.slot_id
                HAVING COUNT(*) > 1 AND SUM(b.course_id IS NOT NULL) > 0
            )
            """
        ).fetchone()[0]
        assert shared_course_slots == 0

        proxy = connection.execute(
            """
            SELECT COUNT(*), SUM(u.user_type <> 'Staff')
            FROM bookings b JOIN users u ON u.user_id = b.user_id
            WHERE b.booked_for_user_id IS NOT NULL
            """
        ).fetchone()
        assert proxy[0] > 0 and proxy[1] == 0
    finally:
        connection.close()


def test_seed_lists_different_students_for_each_special_department(tmp_path):
    connection = _seed_database(tmp_path / "special-departments.db")
    try:
        listed = {
            row["department_name"]: row["students"]
            for row in connection.execute(
                """
                SELECT department.department_name, COUNT(*) AS students
                FROM special_resource_access access
                JOIN department department ON department.department_id = access.department_id
                GROUP BY department.department_name
                """
            )
        }
        assert listed == {
            "Computing labs": 40, "Bio labs": 30, "Chemistry labs": 25, "Physics labs": 12
        }
        assert connection.execute(
            "SELECT COUNT(DISTINCT user_id) FROM special_resource_access"
        ).fetchone()[0] == 107
    finally:
        connection.close()


# ------------------------------------------- upcoming session slots (T2-02)


def test_upcoming_session_slots_are_added_for_the_coming_weeks(tmp_path):
    connection = _seed_database(tmp_path / "upcoming.db")
    monday = date(2030, 6, 3)
    try:
        added = Seeder.add_upcoming_session_slots(connection, today=monday, weeks=2)

        session_resources = connection.execute(
            """
            SELECT COUNT(*) FROM resources r
            JOIN resource_type rt ON rt.resource_type_id = r.resource_type_id
            WHERE rt.resource_type_name = 'Academic Support Session' AND r.is_active = 1
            """
        ).fetchone()[0]
        per_day = len(seeder_module.UPCOMING_SESSION_SLOTS)
        assert added == session_resources * 10 * per_day

        upcoming = connection.execute(
            "SELECT * FROM session_slot WHERE session_date >= ?", (monday.isoformat(),)
        ).fetchall()
        assert len(upcoming) == added
        for slot in upcoming:
            day = date.fromisoformat(slot["session_date"])
            assert monday <= day < monday + timedelta(weeks=2)
            assert day.weekday() < 5
            assert OPENING_TIME <= slot["start_time"] < slot["end_time"] <= CLOSING_TIME
        # A small-group session makes "full" easy to demonstrate.
        assert min(slot["max_attendees"] for slot in upcoming) <= 3
        assert connection.execute(
            "SELECT COUNT(*) FROM bookings WHERE booking_date >= ?", (monday.isoformat(),)
        ).fetchone()[0] == 0
    finally:
        connection.close()


def test_adding_upcoming_session_slots_twice_adds_nothing_new(tmp_path):
    connection = _seed_database(tmp_path / "upcoming-twice.db")
    monday = date(2030, 6, 3)
    try:
        first = Seeder.add_upcoming_session_slots(connection, today=monday, weeks=1)
        total = connection.execute("SELECT COUNT(*) FROM session_slot").fetchone()[0]

        assert first > 0
        assert Seeder.add_upcoming_session_slots(connection, today=monday, weeks=1) == 0
        assert connection.execute("SELECT COUNT(*) FROM session_slot").fetchone()[0] == total
    finally:
        connection.close()


# --------------------------------------------- session slot seed data (T2-04)


def test_seeded_sessions_never_seat_one_person_twice(tmp_path):
    connection = _seed_database(tmp_path / "no-double-seat.db")
    try:
        assert connection.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT b.slot_id, COALESCE(b.booked_for_user_id, b.user_id) AS attendee
                FROM bookings b
                JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
                WHERE b.slot_id IS NOT NULL
                  AND s.booking_status_text IN ('Booked', 'Attended', 'No-show')
                GROUP BY b.slot_id, attendee
                HAVING COUNT(*) > 1
            )
            """
        ).fetchone()[0] == 0
    finally:
        connection.close()


def test_seeded_session_seat_counts_leave_out_cancelled_places(tmp_path):
    from repositories.session_slot_repository import SessionSlotRepository

    connection = _seed_database(tmp_path / "seat-counts.db")
    try:
        places = {
            row["slot_id"]: (row["active"], row["total"])
            for row in connection.execute(
                """
                SELECT b.slot_id,
                       SUM(s.booking_status_text <> 'Cancelled') AS active,
                       COUNT(*) AS total
                FROM bookings b
                JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
                WHERE b.slot_id IS NOT NULL
                GROUP BY b.slot_id
                """
            )
        }
        slots = SessionSlotRepository(connection).fetch_session_slots()

        assert len(slots) == 240
        for slot in slots:
            active, _ = places.get(slot.slot_id, (0, 0))
            assert slot.seats_taken == active <= slot.max_attendees
        # The seed includes cancelled places, so leaving them out is really tested.
        assert any(active < total for active, total in places.values())
    finally:
        connection.close()


def test_upcoming_slots_leave_the_semester_slots_unchanged(tmp_path):
    connection = _seed_database(tmp_path / "semester-unchanged.db")
    try:
        before = [tuple(row) for row in connection.execute("SELECT * FROM session_slot ORDER BY slot_id")]
        Seeder.add_upcoming_session_slots(connection, today=date(2030, 6, 3), weeks=1)
        after = [
            tuple(row)
            for row in connection.execute(
                "SELECT * FROM session_slot WHERE slot_id <= ? ORDER BY slot_id", (len(before),)
            )
        ]
        assert after == before
    finally:
        connection.close()


# ----------------------------------- mock advance booking on a closed day (T2-05)


def test_disruption_demo_creates_advance_bookings_on_a_closed_day(tmp_path):
    connection = _seed_database(tmp_path / "disruption.db")
    monday = date(2030, 6, 3)
    try:
        created = Seeder.add_disruption_demo(connection, today=monday)

        rows = connection.execute(
            """
            SELECT b.booking_date, b.created_at, u.user_institutional_id, r.name
            FROM bookings b
            JOIN booking_resource br ON br.booking_id = b.booking_id
            JOIN resources r ON r.resource_id = br.resource_id
            JOIN users u ON u.user_id = b.user_id
            WHERE b.booking_date >= ?
            """,
            (monday.isoformat(),),
        ).fetchall()
        assert created == len(rows) == 2
        assert {row["user_institutional_id"] for row in rows} == {"STU000001", "STU000002"}
        for row in rows:
            day = date.fromisoformat(row["booking_date"])
            assert day >= monday + timedelta(days=10) and day.weekday() < 5
            assert row["name"] == "Study Room 1"
            # booked weeks in advance, before the room became unavailable
            assert date.fromisoformat(row["created_at"][:10]) <= monday - timedelta(days=14)
        [closure] = connection.execute(
            "SELECT closure_date FROM resource_closure WHERE closure_date >= ?",
            (monday.isoformat(),),
        ).fetchall()
        assert closure["closure_date"] == rows[0]["booking_date"]
        assert Seeder.add_disruption_demo(connection, today=monday) == 0  # added once only
    finally:
        connection.close()
