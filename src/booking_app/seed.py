import argparse
import random
import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

from booking_app.config import CLOSING_TIME, OPENING_TIME
from booking_app.db import get_connection, initialize_database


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
    ("SCI101", "Applied Science", "Applied Sciences"),
    ("SCI202", "Environmental Studies", "Applied Sciences"),
    ("ART101", "Creative Practice", "Arts and Humanities"),
    ("HUM202", "History and Culture", "Arts and Humanities"),
    ("BUS101", "Business Studies", "Business and Management"),
    ("ENG101", "Engineering Design", "Engineering"),
    ("HLS101", "Health Sciences", "Health and Life Sciences"),
    ("SOC101", "Social Policy", "Social Sciences"),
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

_ACTIVE_STATUSES = ("Booked", "Attended", "No-show")


def _insert_reference_data(connection: sqlite3.Connection) -> None:
    if not connection.execute(
        "SELECT EXISTS (SELECT 1 FROM resource_types)"
    ).fetchone()[0]:
        connection.executemany(
            "INSERT INTO resource_types (name) VALUES (?)",
            (
                (name,)
                for name in (
                    "Study Room",
                    "Computer Lab",
                    "Specialist Equipment",
                    "Academic Support Session",
                    "Group-work Space",
                )
            ),
        )
    if not connection.execute(
        "SELECT EXISTS (SELECT 1 FROM booking_statuses)"
    ).fetchone()[0]:
        connection.executemany(
            "INSERT INTO booking_statuses (name) VALUES (?)",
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
        application_tables = {
            "departments",
            "courses",
            "users",
            "resources",
            "bookings",
            "audit_log",
        }
        required_tables = application_tables | {
            "resource_types",
            "booking_statuses",
        }
        if not required_tables <= tables:
            connection.close()
            raise sqlite3.DatabaseError(
                f"{db_path} has an incomplete booking schema; use --reset to recreate it"
            )
        existing_data = any(
            table in tables
            and connection.execute(
                f"SELECT EXISTS (SELECT 1 FROM {table} LIMIT 1)"
            ).fetchone()[0]
            for table in application_tables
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
        "INSERT INTO departments (name) VALUES (?)",
        ((department,) for department in DEPARTMENTS),
    )
    department_ids = {
        row["name"]: row["id"]
        for row in connection.execute("SELECT id, name FROM departments")
    }
    connection.executemany(
        """
        INSERT INTO courses (code, name, department_id)
        VALUES (?, ?, ?)
        """,
        (
            (code, name, department_ids[department])
            for code, name, department in COURSES
        ),
    )
    resource_type_ids = {
        row["name"]: row["id"]
        for row in connection.execute("SELECT id, name FROM resource_types")
    }
    connection.executemany(
        """
        INSERT INTO resources (name, resource_type_id, capacity)
        VALUES (?, ?, ?)
        """,
        (
            (name, resource_type_ids[resource_type], capacity)
            for name, resource_type, capacity in RESOURCES
        ),
    )


def _insert_users(connection: sqlite3.Connection, rng: random.Random) -> list[int]:
    department_ids = {
        row["name"]: row["id"]
        for row in connection.execute("SELECT id, name FROM departments")
    }
    courses_by_department = {
        department: [
            row["id"]
            for row in connection.execute(
                """
                SELECT id FROM courses
                WHERE department_id = ?
                ORDER BY id
                """,
                (department_id,),
            )
        ]
        for department, department_id in department_ids.items()
    }
    users = []
    student_ids = []

    for number in range(1, 191):
        department = rng.choice(DEPARTMENTS)
        users.append(
            (
                "Student",
                f"STU{number:06d}",
                f"Synthetic Student {number:03d}",
                department_ids[department],
                rng.choice(courses_by_department[department]),
            )
        )
    for number in range(1, 10):
        department = rng.choice(DEPARTMENTS)
        users.append(
            (
                "Staff",
                f"STF{number:06d}",
                f"Synthetic Staff {number:03d}",
                department_ids[department],
                None,
            )
        )
    users.append(
        (
            "Manager",
            "MGR000001",
            "Synthetic Manager 001",
            department_ids[DEPARTMENTS[0]],
            None,
        )
    )

    connection.executemany(
        """
        INSERT INTO users (
            user_type, institutional_id, display_name, department_id, course_id
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        users,
    )
    student_ids.extend(
        row["id"]
        for row in connection.execute(
            "SELECT id FROM users WHERE user_type = 'Student' ORDER BY id"
        )
    )
    student_ids.extend(
        row["id"]
        for row in connection.execute(
            "SELECT id FROM users WHERE user_type = 'Staff' ORDER BY id"
        )
    )
    return student_ids


def _booking_resource_ids(connection: sqlite3.Connection) -> list[int]:
    return [
        row["id"]
        for row in connection.execute("SELECT id FROM resources ORDER BY id")
    ]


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
) -> bool:
    return (
        connection.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM bookings b
                JOIN booking_statuses s ON s.id = b.status_id
                WHERE b.resource_id = ?
                  AND b.booking_date = ?
                  AND s.name IN (?, ?, ?)
                  AND ? < b.end_time
                  AND ? > b.start_time
            )
            """,
            (
                resource_id,
                booking_date.isoformat(),
                *_ACTIVE_STATUSES,
                start_time,
                end_time,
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
        bookable_user_ids = _insert_users(connection, rng)
        resources = _booking_resource_ids(connection)
        active_status_ids = {
            row["name"]: row["id"]
            for row in connection.execute(
                "SELECT id, name FROM booking_statuses WHERE name IN (?, ?, ?)",
                _ACTIVE_STATUSES,
            )
        }
        cancelled_status_id = connection.execute(
            "SELECT id FROM booking_statuses WHERE name = ?",
            ("Cancelled",),
        ).fetchone()["id"]

        resource_assignments = [
            resource_id
            for resource_id in resources[:10]
            for _ in range(266)
        ] + [resource_id for resource_id in resources[10:] for _ in range(20)]
        resource_assignments.extend(
            rng.choice(resources) for _ in range(CANCELLED_COUNT)
        )
        statuses = _booking_statuses(rng)
        rng.shuffle(resource_assignments)
        for resource_id, status in zip(resource_assignments, statuses):
            for _ in range(1000):
                booking_date, start_time, end_time = _choose_slot(rng)
                status_id = (
                    cancelled_status_id
                    if status == "Cancelled"
                    else active_status_ids[status]
                )
                if status == "Cancelled" or not _has_active_conflict(
                    connection, resource_id, booking_date, start_time, end_time
                ):
                    break
            else:
                raise RuntimeError(
                    "Could not find a conflict-free slot after 1000 attempts "
                    f"for resource {resource_id}"
                )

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

            connection.execute(
                """
                INSERT INTO bookings (
                    user_id, resource_id, booking_date, start_time, end_time,
                    status_id, reason, created_at, updated_at, cancelled_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rng.choice(bookable_user_ids),
                    resource_id,
                    booking_date.isoformat(),
                    start_time,
                    end_time,
                    status_id,
                    rng.choice(BOOKING_REASONS),
                    created_at.isoformat(sep=" ", timespec="seconds"),
                    updated_at.isoformat(sep=" ", timespec="seconds"),
                    cancelled_at.isoformat(sep=" ", timespec="seconds")
                    if cancelled_at
                    else None,
                ),
            )

        connection.commit()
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
    print(
        f"Seeded {counts['bookings']} bookings "
        f"({counts['cancelled_bookings']} cancelled) into {args.db}."
    )


if __name__ == "__main__":
    main()