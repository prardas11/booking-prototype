import argparse
import random
import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

from booking_app.config import CLOSING_TIME, OPENING_TIME
from booking_app.db import (
    check_foreign_keys,
    get_connection,
    initialize_database,
    migrate_database,
)


DEFAULT_SEED = 42
SEMESTER_START = date(2025, 9, 1)
SEMESTER_WEEKS = 12
BOOKING_COUNT = 3000
CANCELLED_COUNT = 300

DEPARTMENTS = (
    "Applied Sciences",
    "Arts and Humanities",
    "Business and Management",
    "Engineering",
    "Health and Life Sciences",
    "Social Sciences",
)

COURSES = (
    ("Applied Science", "Applied Sciences"),
    ("Environmental Studies", "Applied Sciences"),
    ("Creative Practice", "Arts and Humanities"),
    ("History and Culture", "Arts and Humanities"),
    ("Business Studies", "Business and Management"),
    ("Engineering Design", "Engineering"),
    ("Health Sciences", "Health and Life Sciences"),
    ("Social Policy", "Social Sciences"),
)

RESOURCE_TYPES = (
    ("Study Room", 12),
    ("Computer Lab", 40),
    ("Specialist Equipment", 6),
    ("Academic Support Session", 30),
    ("Group-work Space", 20),
)

RESOURCES = (
    ("Study Room 1", "Study Room", 4),
    ("Study Room 2", "Study Room", 6),
    ("Study Room 3", "Study Room", 8),
    ("Computer Lab 1", "Computer Lab", 20),
    ("Computer Lab 2", "Computer Lab", 24),
    ("Computer Lab 3", "Computer Lab", 16),
    ("Specialist Equipment 1", "Specialist Equipment", 1),
    ("Specialist Equipment 2", "Specialist Equipment", 1),
    ("Academic Support Session 1", "Academic Support Session", 1),
    ("Academic Support Session 2", "Academic Support Session", 1),
    ("Group-work Space 1", "Group-work Space", 8),
    ("Group-work Space 2", "Group-work Space", 10),
)

BOOKING_REASONS = (
    "Independent study",
    "Coursework preparation",
    "Group project meeting",
    "Practical skills practice",
    "Academic support appointment",
)

SESSION_SLOTS = (
    (time(9, 0), time(10, 0), 50),
    (time(13, 0), time(14, 0), 50),
)

# Upcoming sessions keep the live app bookable on any date; the 2025 semester stays fixed.
UPCOMING_SLOT_WEEKS = 4
UPCOMING_SESSION_SLOTS = (
    (time(9, 0), time(10, 0), 50),
    (time(13, 0), time(14, 0), 50),
    (time(16, 0), time(17, 0), 3),  # small-group session
)

_ACTIVE_STATUSES = ("Booked", "Attended", "No-show")


def _insert_reference_data(connection: sqlite3.Connection) -> None:
    if not connection.execute("SELECT EXISTS (SELECT 1 FROM resource_type)").fetchone()[0]:
        connection.executemany(
            """
            INSERT INTO resource_type (resource_type_name, resource_max_capacity)
            VALUES (?, ?)
            """,
            RESOURCE_TYPES,
        )
    if not connection.execute(
        "SELECT EXISTS (SELECT 1 FROM booking_statuses)"
    ).fetchone()[0]:
        connection.executemany(
            "INSERT INTO booking_statuses (booking_status_text) VALUES (?)",
            ((name,) for name in ("Booked", "Cancelled", "Attended", "No-show")),
        )


def _prepare_database(db_path: Path, reset: bool) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if reset and db_path.exists():
        db_path.unlink()

    connection = get_connection(db_path)
    tables = {
        row["name"]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    if not tables:
        initialize_database(connection)
    else:
        current_tables = {
            "department",
            "course",
            "users",
            "locations",
            "resource_type",
            "resources",
            "session_slot",
            "resource_closure",
            "booking_statuses",
            "bookings",
            "booking_resource",
            "audit_log",
        }
        legacy_tables = {
            "departments",
            "courses",
            "users",
            "resource_types",
            "resources",
            "booking_statuses",
            "bookings",
            "audit_log",
        }

        if current_tables <= tables:
            pass
        elif legacy_tables <= tables:
            migrate_database(connection)
            tables = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            if not current_tables <= tables:
                connection.close()
                raise sqlite3.DatabaseError(
                    f"{db_path} migration to current schema failed; use --reset to recreate it"
                )
        else:
            connection.close()
            raise sqlite3.DatabaseError(
                f"{db_path} has an incomplete booking schema; use --reset to recreate it"
            )

        existing_data = any(
            connection.execute(
                f"SELECT EXISTS (SELECT 1 FROM {table} LIMIT 1)"
            ).fetchone()[0]
            for table in ("users", "resources", "bookings", "audit_log")
        )
        if existing_data:
            connection.close()
            raise FileExistsError(
                f"{db_path} already contains application data; use --reset to replace it"
            )

    return connection


def _insert_lookups_and_resources(connection: sqlite3.Connection) -> None:
    _insert_reference_data(connection)
    connection.executemany(
        "INSERT INTO department (department_name) VALUES (?)",
        ((department,) for department in DEPARTMENTS),
    )
    department_ids = {
        row["department_name"]: row["department_id"]
        for row in connection.execute(
            "SELECT department_id, department_name FROM department"
        )
    }
    connection.executemany(
        """
        INSERT INTO course (course_name, department_id)
        VALUES (?, ?)
        """,
        (
            (name, department_ids[department])
            for name, department in COURSES
        ),
    )
    resource_type_ids = {
        row["resource_type_name"]: row["resource_type_id"]
        for row in connection.execute(
            "SELECT resource_type_id, resource_type_name FROM resource_type"
        )
    }

    locations: list[int] = []
    for index, _ in enumerate(RESOURCES, start=1):
        cursor = connection.execute(
            """
            INSERT INTO locations (location_name, location_type, floor, room_num, step_free_access)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "Main Library",
                "Room",
                (index % 4) + 1,
                f"L{100 + index}",
                1,
            ),
        )
        locations.append(cursor.lastrowid)

    departments = list(department_ids.values())
    connection.executemany(
        """
        INSERT INTO resources (
            location_id, resource_type_id, department_id, name, capacity,
            weekend_open, open_time, close_time
        )
        VALUES (?, ?, ?, ?, ?, 1, ?, ?)
        """,
        (
            (
                locations[index],
                resource_type_ids[resource_type],
                departments[index % len(departments)],
                name,
                capacity,
                OPENING_TIME,
                CLOSING_TIME,
            )
            for index, (name, resource_type, capacity) in enumerate(RESOURCES)
        ),
    )


def _insert_users(connection: sqlite3.Connection, rng: random.Random) -> list[int]:
    department_ids = {
        row["department_name"]: row["department_id"]
        for row in connection.execute(
            "SELECT department_id, department_name FROM department"
        )
    }
    courses_by_department = {
        department: [
            row["course_id"]
            for row in connection.execute(
                """
                SELECT course_id FROM course
                WHERE department_id = ?
                ORDER BY course_id
                """,
                (department_id,),
            )
        ]
        for department, department_id in department_ids.items()
    }
    users = []
    seeded_user_ids = []

    for number in range(1, 191):
        department = rng.choice(DEPARTMENTS)
        users.append(
            (
                department_ids[department],
                f"STU{number:06d}",
                f"Synthetic Student {number:03d}",
                "Student",
                rng.choice(courses_by_department[department]),
            )
        )
    for number in range(1, 10):
        department = rng.choice(DEPARTMENTS)
        users.append(
            (
                department_ids[department],
                f"STF{number:06d}",
                f"Synthetic Staff {number:03d}",
                "Staff",
                None,
            )
        )
    users.append(
        (
            department_ids[DEPARTMENTS[0]],
            "MGR000001",
            "Synthetic Manager 001",
            "Manager",
            None,
        )
    )

    connection.executemany(
        """
        INSERT INTO users (
            department_id,
            user_institutional_id,
            user_display_name,
            user_email,
            user_type,
            course_id
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            (
                department_id,
                institutional_id,
                display_name,
                f"{institutional_id.lower()}@example.invalid",
                user_type,
                course_id,
            )
            for department_id, institutional_id, display_name, user_type, course_id in users
        ),
    )
    seeded_user_ids.extend(
        row["user_id"]
        for row in connection.execute(
            "SELECT user_id FROM users WHERE user_type = 'Student' ORDER BY user_id"
        )
    )
    seeded_user_ids.extend(
        row["user_id"]
        for row in connection.execute(
            "SELECT user_id FROM users WHERE user_type = 'Staff' ORDER BY user_id"
        )
    )
    return seeded_user_ids


def _booking_resource_ids(connection: sqlite3.Connection) -> list[int]:
    return [
        row["resource_id"]
        for row in connection.execute("SELECT resource_id FROM resources ORDER BY resource_id")
    ]


def _insert_session_slots(
    connection: sqlite3.Connection,
) -> dict[int, list[tuple[int, date, str, str]]]:
    resource_ids = [
        row["resource_id"]
        for row in connection.execute(
            """
            SELECT r.resource_id
            FROM resources r
            JOIN resource_type rt ON rt.resource_type_id = r.resource_type_id
            WHERE rt.resource_type_name = 'Academic Support Session'
            ORDER BY r.resource_id
            """
        )
    ]

    slots_by_resource: dict[int, list[tuple[int, date, str, str]]] = {
        resource_id: [] for resource_id in resource_ids
    }
    for resource_id in resource_ids:
        for day_offset in range(SEMESTER_WEEKS * 7):
            session_date = SEMESTER_START + timedelta(days=day_offset)
            if session_date.weekday() >= 5:
                continue
            for start_time, end_time, max_attendees in SESSION_SLOTS:
                start_text = start_time.strftime("%H:%M")
                end_text = end_time.strftime("%H:%M")
                cursor = connection.execute(
                    """
                    INSERT INTO session_slot (
                        resource_id,
                        session_date,
                        start_time,
                        end_time,
                        max_attendees
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        resource_id,
                        session_date.isoformat(),
                        start_text,
                        end_text,
                        max_attendees,
                    ),
                )
                slots_by_resource[resource_id].append(
                    (cursor.lastrowid, session_date, start_text, end_text)
                )

    return slots_by_resource


def add_upcoming_session_slots(
    connection: sqlite3.Connection,
    *,
    today: date | None = None,
    weeks: int = UPCOMING_SLOT_WEEKS,
) -> int:
    """Add weekday session slots from today for the coming weeks, and return how many.

    Existing slots are kept, so this is safe to run every time the app starts.
    Closed dates and inactive resources are skipped. No bookings are created.
    """
    tables = {
        row[0]
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    if "session_slot" not in tables:
        return 0

    today = today or date.today()
    resource_ids = [
        row[0]
        for row in connection.execute(
            """
            SELECT r.resource_id
            FROM resources r
            JOIN resource_type rt ON rt.resource_type_id = r.resource_type_id
            WHERE rt.resource_type_name = 'Academic Support Session'
              AND r.is_active = 1
            ORDER BY r.resource_id
            """
        )
    ]
    added = 0
    for day_offset in range(weeks * 7):
        day = today + timedelta(days=day_offset)
        if day.weekday() >= 5:
            continue
        session_date = day.isoformat()
        for resource_id in resource_ids:
            for start_time, end_time, max_attendees in UPCOMING_SESSION_SLOTS:
                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO session_slot (
                        resource_id, session_date, start_time, end_time, max_attendees
                    )
                    SELECT ?, ?, ?, ?, ?
                    WHERE NOT EXISTS (
                        SELECT 1 FROM resource_closure c
                        WHERE c.closure_date = ?
                          AND (c.resource_id IS NULL OR c.resource_id = ?)
                    )
                    """,
                    (
                        resource_id,
                        session_date,
                        start_time.strftime("%H:%M"),
                        end_time.strftime("%H:%M"),
                        max_attendees,
                        session_date,
                        resource_id,
                    ),
                )
                added += cursor.rowcount
    connection.commit()
    return added


def _choose_slot(rng: random.Random) -> tuple[date, str, str]:
    semester_days = SEMESTER_WEEKS * 7
    if rng.random() < 0.60:
        day_offset = rng.randrange(semester_days // 7) * 7 + rng.randint(1, 3)
        start_minutes = rng.randrange(13 * 60, 17 * 60, 30)
    else:
        day_offset = rng.randrange(semester_days)
        opening_minutes = _minutes(OPENING_TIME)
        closing_minutes = _minutes(CLOSING_TIME)
        start_minutes = rng.randrange(opening_minutes, closing_minutes, 30)

    booking_date = SEMESTER_START + timedelta(days=day_offset)
    remaining_minutes = _minutes(CLOSING_TIME) - start_minutes
    durations = [30, 60, 90, 120]
    weights = [3, 5, 2, 1]
    available = [
        (duration, weight)
        for duration, weight in zip(durations, weights)
        if duration <= remaining_minutes
    ]
    duration = rng.choices(
        [item[0] for item in available],
        weights=[item[1] for item in available],
        k=1,
    )[0]
    return (
        booking_date,
        _format_time(start_minutes),
        _format_time(start_minutes + duration),
    )


def _minutes(value: str) -> int:
    hours, minutes = (int(part) for part in value.split(":"))
    return hours * 60 + minutes


def _format_time(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _has_active_conflict(
    connection: sqlite3.Connection,
    resource_id: int,
    booking_date: date,
    start_time: str,
    end_time: str,
    slot_id: int | None = None,
) -> bool:
    # Bookings that share a session slot are attendees of one session, not a clash.
    return (
        connection.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM bookings b
                JOIN booking_resource br ON br.booking_id = b.booking_id
                JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
                WHERE br.resource_id = ?
                  AND b.booking_date = ?
                  AND s.booking_status_text IN (?, ?, ?)
                  AND ? < b.end_time
                  AND ? > b.start_time
                  AND (? IS NULL OR b.slot_id IS NULL OR b.slot_id <> ?)
            )
            """,
            (
                resource_id,
                booking_date.isoformat(),
                *_ACTIVE_STATUSES,
                start_time,
                end_time,
                slot_id,
                slot_id,
            ),
        ).fetchone()[0]
        == 1
    )


def _booking_statuses(rng: random.Random) -> list[str]:
    statuses = (
        ["Booked"] * 2200
        + ["Attended"] * 400
        + ["No-show"] * 100
        + ["Cancelled"] * CANCELLED_COUNT
    )
    rng.shuffle(statuses)
    return statuses


def seed_database(
    db_path: str | Path,
    seed: int = DEFAULT_SEED,
    reset: bool = False,
) -> dict[str, int]:
    """Create the deterministic 12-week synthetic semester dataset."""
    database_path = Path(db_path)
    rng = random.Random(seed)
    connection = _prepare_database(database_path, reset)
    try:
        _insert_lookups_and_resources(connection)
        session_slots_by_resource = _insert_session_slots(connection)
        bookable_user_ids = _insert_users(connection, rng)
        staff_user_ids = [
            row["user_id"]
            for row in connection.execute(
                """
                SELECT user_id
                FROM users
                WHERE user_type = 'Staff'
                ORDER BY user_id
                """
            )
        ]
        course_ids = [
            row["course_id"]
            for row in connection.execute(
                "SELECT course_id FROM course ORDER BY course_id"
            )
        ]
        course_booking_target = 120
        resources = _booking_resource_ids(connection)
        active_status_ids = {
            row["booking_status_text"]: row["booking_status_id"]
            for row in connection.execute(
                """
                SELECT booking_status_id, booking_status_text
                FROM booking_statuses
                WHERE booking_status_text IN (?, ?, ?)
                """,
                _ACTIVE_STATUSES,
            )
        }
        cancelled_status_id = connection.execute(
            """
            SELECT booking_status_id
            FROM booking_statuses
            WHERE booking_status_text = ?
            """,
            ("Cancelled",),
        ).fetchone()["booking_status_id"]

        resource_assignments = [
            resource_id
            for resource_id in resources[:10]
            for _ in range(266)
        ] + [resource_id for resource_id in resources[10:] for _ in range(20)]
        resource_assignments.extend(
            rng.choice(resources) for _ in range(CANCELLED_COUNT)
        )
        statuses = _booking_statuses(rng)
        slot_attendees: dict[int, set[int]] = {}
        course_slots: set[int] = set()
        student_user_ids = [
            row["user_id"]
            for row in connection.execute(
                "SELECT user_id FROM users WHERE user_type = 'Student' ORDER BY user_id"
            )
        ]
        staff_user_id_set = set(staff_user_ids)
        rng.shuffle(resource_assignments)
        for resource_id, status in zip(resource_assignments, statuses):
            booking_status_id = (
                cancelled_status_id
                if status == "Cancelled"
                else active_status_ids[status]
            )
            slot_id = None
            slot_candidates = session_slots_by_resource.get(resource_id)
            for _ in range(1000):
                use_session_slot = bool(slot_candidates) and (
                    status == "Cancelled" or rng.random() < 0.20
                )
                if use_session_slot:
                    (
                        slot_id,
                        booking_date,
                        start_time,
                        end_time,
                    ) = rng.choice(slot_candidates)
                else:
                    booking_date, start_time, end_time = _choose_slot(rng)
                    slot_id = None
                if (
                    slot_id is not None
                    and status != "Cancelled"
                    and slot_id in course_slots
                ):
                    continue  # a course booking takes the whole slot
                if status == "Cancelled" or not _has_active_conflict(
                    connection, resource_id, booking_date, start_time, end_time, slot_id
                ):
                    break
            else:
                raise RuntimeError(
                    "Could not find a conflict-free slot after 1000 attempts "
                    f"for resource {resource_id}"
                )

            user_id = rng.choice(bookable_user_ids)
            booked_for_user_id = None
            course_id = None
            if (
                slot_id is not None
                and status != "Cancelled"
                and course_booking_target > 0
                and not slot_attendees.get(slot_id)
                and rng.random() < 0.3  # most slots stay open to many attendees
            ):
                user_id = rng.choice(staff_user_ids)
                course_id = rng.choice(course_ids)
                course_booking_target -= 1
            elif user_id in staff_user_id_set and rng.random() < 0.5:
                booked_for_user_id = rng.choice(student_user_ids)

            if slot_id is not None and status != "Cancelled":
                attendees = slot_attendees.setdefault(slot_id, set())
                if course_id:
                    course_slots.add(slot_id)
                    attendees.add(user_id)
                else:
                    # A person attends a given slot at most once.
                    while (booked_for_user_id or user_id) in attendees:
                        if booked_for_user_id:
                            booked_for_user_id = rng.choice(student_user_ids)
                        else:
                            user_id = rng.choice(bookable_user_ids)
                    attendees.add(booked_for_user_id or user_id)

            booking_start = datetime.combine(
                booking_date, time.fromisoformat(start_time)
            )
            created_at = booking_start - timedelta(days=rng.randint(1, 30))
            updated_at = (
                datetime.combine(booking_date, time.fromisoformat(end_time))
                if status in ("Attended", "No-show")
                else created_at
            )
            cancelled_at = None
            if status == "Cancelled":
                seconds_before_booking = int(
                    (booking_start - created_at).total_seconds()
                )
                cancelled_at = (
                    created_at
                    + timedelta(seconds=rng.randrange(seconds_before_booking))
                )
                updated_at = cancelled_at

            cursor = connection.execute(
                """
                INSERT INTO bookings (
                    user_id,
                    booking_date,
                    start_time,
                    end_time,
                    booking_status_id,
                    booking_reason,
                    created_at,
                    updated_at,
                    cancelled_at,
                    course_id,
                    slot_id,
                    booked_for_user_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    booking_date.isoformat(),
                    start_time,
                    end_time,
                    booking_status_id,
                    rng.choice(BOOKING_REASONS),
                    created_at.isoformat(sep=" ", timespec="seconds"),
                    updated_at.isoformat(sep=" ", timespec="seconds"),
                    cancelled_at.isoformat(sep=" ", timespec="seconds")
                    if cancelled_at
                    else None,
                    course_id,
                    slot_id,
                    booked_for_user_id,
                ),
            )
            connection.execute(
                """
                INSERT INTO booking_resource (booking_id, resource_id, quantity)
                VALUES (?, ?, ?)
                """,
                (cursor.lastrowid, resource_id, 1),
            )

        connection.commit()
        check_foreign_keys(connection)
        return {
            "departments": len(DEPARTMENTS),
            "courses": len(COURSES),
            "resources": len(RESOURCES),
            "users": len(bookable_user_ids) + 1,
            "bookings": BOOKING_COUNT,
            "cancelled_bookings": CANCELLED_COUNT,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create deterministic synthetic booking data."
    )
    parser.add_argument("--db", type=Path, default=Path("data/bookings.db"))
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()

    counts = seed_database(args.db, seed=args.seed, reset=args.reset)
    connection = get_connection(args.db)
    try:
        upcoming = add_upcoming_session_slots(connection)
    finally:
        connection.close()
    print(
        f"Seeded {counts['bookings']} bookings "
        f"({counts['cancelled_bookings']} cancelled) into {args.db}, "
        f"plus {upcoming} upcoming session slots."
    )


if __name__ == "__main__":
    main()
