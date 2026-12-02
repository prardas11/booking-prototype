import argparse
import csv
import random
import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

import config
from config import CLOSING_TIME, OPENING_TIME
from models.user import Role, WarwickPerson, WarwickStudent
from repositories.database import Database
from repositories.department_repository import DepartmentRepository
from repositories.resource_repository import ResourceRepository
from repositories.user_repository import UserRepository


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
SPECIAL_DEPARTMENTS = ("Computing labs", "Bio labs", "Chemistry labs", "Physics labs")
# Students listed for each special department (BR-37); sizes differ so the
# special-access analytics have something to compare.
SPECIAL_ACCESS_STUDENTS = {
    "Computing labs": 40,
    "Bio labs": 30,
    "Chemistry labs": 25,
    "Physics labs": 12,
}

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
SPECIAL_RESOURCES = (
    ("Bio Lab 1", "Computer Lab", 20, "Bio labs"),
    ("Fume Hood Bay 1", "Specialist Equipment", 4, "Chemistry labs"),
    ("Spectrometer Suite", "Specialist Equipment", 2, "Chemistry labs"),
    ("Optics Bench 1", "Specialist Equipment", 3, "Physics labs"),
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

# Mock advance bookings hit by a later closure, for the T2-05 dashboard demo.
DEMO_CLOSURE_REASON = "Maintenance (demo data)"
_DEMO_RESOURCE = "Study Room 1"
_DEMO_ADVANCE_BOOKINGS = (
    ("STU000001", "10:00", "12:00", "Group project meeting"),
    ("STU000002", "13:00", "14:00", "Independent study"),
)

# Upcoming sessions keep the live app bookable on any date; the 2025 semester stays fixed.
UPCOMING_SLOT_WEEKS = 4
UPCOMING_SESSION_SLOTS = (
    (time(9, 0), time(10, 0), 50),
    (time(13, 0), time(14, 0), 50),
    (time(16, 0), time(17, 0), 3),  # small-group session
)

_ACTIVE_STATUSES = ("Booked", "Attended", "No-show")
_WARWICK_CSV_FIELDS = (
    "student_id",
    "email",
    "first_name",
    "last_name",
    "department_code",
    "course_code",
    "year_of_study",
    "enrolment_status",
)
_WARWICK_PEOPLE_CSV_FIELDS = (
    "institutional_id",
    "email",
    "first_name",
    "last_name",
    "role",
    "department_code",
    "course_code",
    "active",
)
_WARWICK_ROLE_VALUES: dict[str, Role] = {
    "Student": "Student",
    "Staff": "Staff",
    "Manager": "Manager",
}
_SYNTHETIC_FIRST_NAMES = (
    "Alex",
    "Bailey",
    "Casey",
    "Devon",
    "Emery",
    "Finley",
    "Harper",
    "Jordan",
    "Kai",
    "Logan",
    "Morgan",
    "Parker",
    "Quinn",
    "Riley",
    "Robin",
    "Sam",
    "Taylor",
    "Avery",
    "Cameron",
    "Drew",
)
_SYNTHETIC_LAST_NAMES = (
    "Ashford",
    "Bennett",
    "Carter",
    "Dawson",
    "Ellis",
    "Fletcher",
    "Gray",
    "Hayes",
    "Irwin",
    "James",
    "Kendall",
    "Lane",
    "Marlow",
    "Nolan",
    "Oakley",
    "Perry",
    "Quincy",
    "Reed",
    "Sawyer",
    "Turner",
    "Vale",
    "Warren",
    "York",
    "Zeller",
)
_SYNTHETIC_COURSE_CODES = tuple(config.WARWICK_COURSE_CODES)


class Seeder:
    @staticmethod
    def generate_warwick_students_csv(
        path: str | Path = config.WARWICK_DATASET_PATH,
        *,
        seed: int = DEFAULT_SEED,
        count: int = 5000,
    ) -> Path:
        """Write a deterministic, explicitly synthetic registration fixture."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(seed)
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=_WARWICK_CSV_FIELDS)
            writer.writeheader()
            for number in range(1, count + 1):
                first = rng.choice(_SYNTHETIC_FIRST_NAMES)
                last = rng.choice(_SYNTHETIC_LAST_NAMES)
                course_code = rng.choice(_SYNTHETIC_COURSE_CODES)
                _, department_name = config.WARWICK_COURSE_CODES[course_code]
                department_code = next(
                    code
                    for code, name in config.WARWICK_DEPARTMENT_CODES.items()
                    if name == department_name
                )
                writer.writerow(
                    {
                        "student_id": str(1_000_000 + number),
                        "email": (f"{first.lower()}.{last.lower()}.{number:04d}@warwick.ac.uk"),
                        "first_name": first,
                        "last_name": last,
                        "department_code": department_code,
                        "course_code": course_code,
                        "year_of_study": rng.randint(1, 4),
                        "enrolment_status": "current" if rng.random() < 0.94 else "inactive",
                    }
                )
        return path

    @staticmethod
    def load_warwick_students(connection: sqlite3.Connection, path: str | Path) -> int:
        """Load a student CSV and resolve its department/course codes to app IDs."""
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f"Warwick student dataset not found: {path}")

        departments, courses = DepartmentRepository(connection).fetch_warwick_reference_ids()
        students: list[WarwickStudent] = []
        with path.open(newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != _WARWICK_CSV_FIELDS:
                raise ValueError(
                    "Warwick student dataset must have columns: " + ", ".join(_WARWICK_CSV_FIELDS)
                )
            for line_number, row in enumerate(reader, start=2):
                student_id = row["student_id"].strip()
                email = row["email"].strip().lower()
                department_code = row["department_code"].strip()
                course_code = row["course_code"].strip()
                if not config.WARWICK_STUDENT_ID_PATTERN.fullmatch(student_id):
                    raise ValueError(f"Invalid student ID in dataset row {line_number}.")
                department_name = config.WARWICK_DEPARTMENT_CODES.get(department_code)
                course_mapping = config.WARWICK_COURSE_CODES.get(course_code)
                if (
                    department_name is None
                    or course_mapping is None
                    or course_mapping[1] != department_name
                ):
                    raise ValueError(f"Unmapped course or department in row {line_number}.")
                course_name = course_mapping[0]
                department_id = departments.get(department_name)
                course_id = courses.get((course_name, department_name))
                if department_id is None or course_id is None:
                    raise ValueError(
                        f"Roster mapping for row {line_number} is missing from the app database."
                    )
                try:
                    year_of_study = int(row["year_of_study"])
                except (TypeError, ValueError) as error:
                    raise ValueError(f"Invalid study year in dataset row {line_number}.") from error
                students.append(
                    WarwickStudent(
                        student_id=student_id,
                        email=email,
                        first_name=row["first_name"].strip(),
                        last_name=row["last_name"].strip(),
                        department_code=department_code,
                        course_code=course_code,
                        year_of_study=year_of_study,
                        enrolment_status=row["enrolment_status"].strip().lower(),
                        department_id=department_id,
                        course_id=course_id,
                    )
                )
        with Database.write_transaction(connection):
            UserRepository(connection).insert_warwick_students(students)
        return len(students)

    @staticmethod
    def generate_warwick_people_csv(
        path: str | Path = config.WARWICK_DATASET_PATH,
        *,
        seed: int = DEFAULT_SEED,
        count: int = 5000,
    ) -> Path:
        """Write a deterministic synthetic directory fixture for all app roles."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        rng = random.Random(seed)
        manager_count = max(1, count // 250) if count >= 3 else 0
        staff_count = max(1, count // 50) if count >= 2 else 0
        staff_count = min(staff_count, count - manager_count)
        role_counts = (
            ("Student", count - staff_count - manager_count, 1_000_000),
            ("Staff", staff_count, 2_000_000),
            ("Manager", manager_count, 3_000_000),
        )
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=_WARWICK_PEOPLE_CSV_FIELDS)
            writer.writeheader()
            for role, role_count, id_offset in role_counts:
                for number in range(1, role_count + 1):
                    first = rng.choice(_SYNTHETIC_FIRST_NAMES)
                    last = rng.choice(_SYNTHETIC_LAST_NAMES)
                    department_code = rng.choice(tuple(config.WARWICK_DEPARTMENT_CODES))
                    course_code = (
                        rng.choice(
                            tuple(
                                code
                                for code, mapping in config.WARWICK_COURSE_CODES.items()
                                if mapping[1] == config.WARWICK_DEPARTMENT_CODES[department_code]
                            )
                        )
                        if role == "Student"
                        else ""
                    )
                    writer.writerow(
                        {
                            "institutional_id": str(id_offset + number),
                            "email": (
                                f"{first.lower()}.{last.lower()}.{id_offset + number}@warwick.ac.uk"
                            ),
                            "first_name": first,
                            "last_name": last,
                            "role": role,
                            "department_code": department_code,
                            "course_code": course_code,
                            "active": (
                                "true" if role != "Student" or rng.random() < 0.94 else "false"
                            ),
                        }
                    )
        return path

    @staticmethod
    def load_warwick_people(connection: sqlite3.Connection, path: str | Path) -> int:
        """Load verified directory records and map their role/department/course."""
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f"Warwick directory dataset not found: {path}")

        departments, courses = DepartmentRepository(connection).fetch_warwick_reference_ids()
        people: list[WarwickPerson] = []
        with path.open(newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != _WARWICK_PEOPLE_CSV_FIELDS:
                raise ValueError(
                    "Warwick directory dataset must have columns: "
                    + ", ".join(_WARWICK_PEOPLE_CSV_FIELDS)
                )
            for line_number, row in enumerate(reader, start=2):
                institutional_id = row["institutional_id"].strip()
                email = row["email"].strip().lower()
                first_name = row["first_name"].strip()
                last_name = row["last_name"].strip()
                department_code = row["department_code"].strip()
                course_code = row["course_code"].strip() or None
                role = _WARWICK_ROLE_VALUES.get(row["role"].strip())
                active_value = row["active"].strip().casefold()
                if not config.WARWICK_USER_ID_PATTERN.fullmatch(institutional_id):
                    raise ValueError(f"Invalid university ID in dataset row {line_number}.")
                if not email.partition("@")[0] or email.rpartition("@")[2] != "warwick.ac.uk":
                    raise ValueError(f"Invalid Warwick email in dataset row {line_number}.")
                if role is None:
                    raise ValueError(f"Invalid role in dataset row {line_number}.")
                if active_value not in {"true", "false", "1", "0"}:
                    raise ValueError(f"Invalid active flag in dataset row {line_number}.")

                department_name = config.WARWICK_DEPARTMENT_CODES.get(department_code)
                department_id = departments.get(department_name) if department_name else None
                if department_id is None:
                    raise ValueError(f"Unmapped department in dataset row {line_number}.")

                course_id = None
                if course_code:
                    course_mapping = config.WARWICK_COURSE_CODES.get(course_code)
                    if course_mapping is None or course_mapping[1] != department_name:
                        raise ValueError(f"Unmapped course in dataset row {line_number}.")
                    course_id = courses.get((course_mapping[0], department_name))
                    if course_id is None:
                        raise ValueError(
                            f"Course mapping in row {line_number} is missing from the app database."
                        )
                elif role == "Student":
                    raise ValueError(f"Student course is required in dataset row {line_number}.")

                people.append(
                    WarwickPerson(
                        institutional_id=institutional_id,
                        email=email,
                        first_name=first_name,
                        last_name=last_name,
                        role=role,
                        department_code=department_code,
                        course_code=course_code,
                        active=active_value in {"true", "1"},
                        department_id=department_id,
                        course_id=course_id,
                    )
                )
        with Database.write_transaction(connection):
            connection.execute("UPDATE warwick_people SET active = 0")
            UserRepository(connection).insert_warwick_people(people)
        return len(people)

    @staticmethod
    def _insert_reference_data(connection: sqlite3.Connection) -> None:
        if not connection.execute("SELECT EXISTS (SELECT 1 FROM resource_type)").fetchone()[0]:
            connection.executemany(
                """
                INSERT INTO resource_type (resource_type_name, resource_max_capacity)
                VALUES (?, ?)
                """,
                RESOURCE_TYPES,
            )
        if not connection.execute("SELECT EXISTS (SELECT 1 FROM booking_statuses)").fetchone()[0]:
            connection.executemany(
                "INSERT INTO booking_statuses (booking_status_text) VALUES (?)",
                ((name,) for name in ("Booked", "Cancelled", "Attended", "No-show")),
            )

    @staticmethod
    def _prepare_database(db_path: Path, reset: bool) -> sqlite3.Connection:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        if reset and db_path.exists():
            db_path.unlink()

        connection = Database(db_path).connect()
        tables = {
            row["name"]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if not tables:
            Database(db_path).initialize(connection)
        else:
            v4_tables = {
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
            current_tables = v4_tables | {"warwick_students", "auth_login_attempts"}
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
            elif v4_tables <= tables:
                Database(db_path).migrate(connection)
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
            elif legacy_tables <= tables:
                Database(db_path).migrate(connection)
                tables = {
                    row["name"]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }
                if v4_tables <= tables and not current_tables <= tables:
                    Database(db_path).migrate(connection)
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
                connection.execute(f"SELECT EXISTS (SELECT 1 FROM {table} LIMIT 1)").fetchone()[0]
                for table in ("users", "resources", "bookings", "audit_log")
            )
            if existing_data:
                connection.close()
                raise FileExistsError(
                    f"{db_path} already contains application data; use --reset to replace it"
                )

        return connection

    @staticmethod
    def _insert_lookups_and_resources(connection: sqlite3.Connection) -> None:
        Seeder._insert_reference_data(connection)
        connection.executemany(
            "INSERT INTO department (department_name) VALUES (?)",
            ((department,) for department in (*DEPARTMENTS, *SPECIAL_DEPARTMENTS)),
        )
        department_ids = {
            row["department_name"]: row["department_id"]
            for row in connection.execute("SELECT department_id, department_name FROM department")
        }
        connection.executemany(
            """
            INSERT INTO course (course_name, department_id)
            VALUES (?, ?)
            """,
            ((name, department_ids[department]) for name, department in COURSES),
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

        departments = [department_ids[department] for department in DEPARTMENTS]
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
                    None
                    if name.startswith("Study Room")
                    else department_ids["Computing labs"]
                    if resource_type == "Computer Lab"
                    else departments[index % len(departments)],
                    name,
                    capacity,
                    OPENING_TIME,
                    CLOSING_TIME,
                )
                for index, (name, resource_type, capacity) in enumerate(RESOURCES)
            ),
        )
        for index, (name, resource_type, capacity, department) in enumerate(SPECIAL_RESOURCES):
            cursor = connection.execute(
                """
                INSERT INTO locations (
                    location_name, location_type, floor, room_num, step_free_access
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                ("Science Building", "Room", 1, f"B{101 + index}", 1),
            )
            connection.execute(
                """
                INSERT INTO resources (
                    location_id, resource_type_id, department_id, name, capacity,
                    weekend_open, open_time, close_time
                )
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    cursor.lastrowid,
                    resource_type_ids[resource_type],
                    department_ids[department],
                    name,
                    capacity,
                    OPENING_TIME,
                    CLOSING_TIME,
                ),
            )

    @staticmethod
    def _insert_users(connection: sqlite3.Connection, rng: random.Random) -> list[int]:
        department_ids = {
            row["department_name"]: row["department_id"]
            for row in connection.execute("SELECT department_id, department_name FROM department")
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

    @staticmethod
    def _booking_resource_ids(connection: sqlite3.Connection) -> list[int]:
        return [
            row["resource_id"]
            for row in connection.execute(
                "SELECT resource_id FROM resources ORDER BY resource_id"
            )
        ]

    @staticmethod
    def _insert_special_resource_access(connection: sqlite3.Connection) -> None:
        """List a different block of students for each special department."""
        repository = ResourceRepository(connection)
        offset = 0
        for department, count in SPECIAL_ACCESS_STUDENTS.items():
            department_id = connection.execute(
                "SELECT department_id FROM department WHERE department_name = ?",
                (department,),
            ).fetchone()["department_id"]
            for row in connection.execute(
                """
                SELECT user_id
                FROM users
                WHERE user_type = 'Student'
                ORDER BY user_id
                LIMIT ? OFFSET ?
                """,
                (count, offset),
            ).fetchall():
                repository.insert_special_resource_access(department_id, row["user_id"])
            offset += count

    @staticmethod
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

    @staticmethod
    def add_upcoming_session_slots(
        connection: sqlite3.Connection,
        *,
        today: date | None = None,
        weeks: int = UPCOMING_SLOT_WEEKS,
    ) -> int:
        """Add weekday session slots from today for the coming weeks; return how many.

        Existing slots are kept, so this is safe to run every time the app starts.
        Closed dates and inactive resources are skipped. No bookings are created.
        """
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

    @staticmethod
    def add_disruption_demo(
        connection: sqlite3.Connection, *, today: date | None = None
    ) -> int:
        """Mock advance bookings that a later closure affects (T2-05).

        Two demo students booked Study Room 1 three weeks ago for a weekday about ten
        days ahead, and the room is now closed that day. Added once while that closure
        is still ahead, so it is safe to run on every app start. Returns how many
        bookings were added.
        """
        today = today or date.today()
        resource = connection.execute(
            "SELECT resource_id FROM resources WHERE name = ?", (_DEMO_RESOURCE,)
        ).fetchone()
        if resource is None:
            return 0
        resource_id = resource[0]
        if connection.execute(
            """
            SELECT 1 FROM resource_closure
            WHERE resource_id = ? AND reason = ? AND closure_date >= ?
            """,
            (resource_id, DEMO_CLOSURE_REASON, today.isoformat()),
        ).fetchone():
            return 0

        def closed(day: date) -> bool:
            return connection.execute(
                """
                SELECT 1 FROM resource_closure
                WHERE closure_date = ? AND (resource_id IS NULL OR resource_id = ?)
                """,
                (day.isoformat(), resource_id),
            ).fetchone() is not None

        day = today + timedelta(days=10)
        while day.weekday() >= 5 or closed(day):
            day += timedelta(days=1)
        booked_at = f"{(today - timedelta(days=21)).isoformat()} 09:15:00"
        booked_status = connection.execute(
            "SELECT booking_status_id FROM booking_statuses WHERE booking_status_text = 'Booked'"
        ).fetchone()[0]
        placeholders = ", ".join("?" for _ in _ACTIVE_STATUSES)

        created = 0
        for institutional_id, start_time, end_time, reason in _DEMO_ADVANCE_BOOKINGS:
            user = connection.execute(
                "SELECT user_id FROM users WHERE user_institutional_id = ?", (institutional_id,)
            ).fetchone()
            if user is None:
                continue
            clash = connection.execute(
                f"""
                SELECT 1
                FROM bookings b
                JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
                JOIN booking_resource br ON br.booking_id = b.booking_id
                WHERE br.resource_id = ? AND b.booking_date = ?
                  AND s.booking_status_text IN ({placeholders})
                  AND ? < b.end_time AND ? > b.start_time
                """,
                (resource_id, day.isoformat(), *_ACTIVE_STATUSES, start_time, end_time),
            ).fetchone()
            if clash:
                continue
            booking_id = connection.execute(
                """
                INSERT INTO bookings (
                    user_id, booking_date, start_time, end_time, booking_status_id,
                    booking_reason, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user[0], day.isoformat(), start_time, end_time, booked_status,
                    reason, booked_at, booked_at,
                ),
            ).lastrowid
            connection.execute(
                "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 1)",
                (booking_id, resource_id),
            )
            connection.execute(
                """
                INSERT INTO audit_log (actor_user_id, action, booking_id, change_summary, changed_at)
                VALUES (?, 'CREATE', ?, ?, ?)
                """,
                (user[0], booking_id, f"Created {day} {start_time}-{end_time}", booked_at),
            )
            created += 1
        connection.execute(
            "INSERT INTO resource_closure (closure_date, resource_id, reason) VALUES (?, ?, ?)",
            (day.isoformat(), resource_id, DEMO_CLOSURE_REASON),
        )
        connection.commit()
        return created

    @staticmethod
    def _choose_slot(rng: random.Random) -> tuple[date, str, str]:
        semester_days = SEMESTER_WEEKS * 7
        if rng.random() < 0.60:
            day_offset = rng.randrange(semester_days // 7) * 7 + rng.randint(1, 3)
            start_minutes = rng.randrange(13 * 60, 17 * 60, 30)
        else:
            day_offset = rng.randrange(semester_days)
            opening_minutes = Seeder._minutes(OPENING_TIME)
            closing_minutes = Seeder._minutes(CLOSING_TIME)
            start_minutes = rng.randrange(opening_minutes, closing_minutes, 30)

        booking_date = SEMESTER_START + timedelta(days=day_offset)
        remaining_minutes = Seeder._minutes(CLOSING_TIME) - start_minutes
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
            Seeder._format_time(start_minutes),
            Seeder._format_time(start_minutes + duration),
        )

    @staticmethod
    def _minutes(value: str) -> int:
        hours, minutes = (int(part) for part in value.split(":"))
        return hours * 60 + minutes

    @staticmethod
    def _format_time(minutes: int) -> str:
        return f"{minutes // 60:02d}:{minutes % 60:02d}"

    @staticmethod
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

    @staticmethod
    def _booking_statuses(rng: random.Random) -> list[str]:
        statuses = (
            ["Booked"] * 2200
            + ["Attended"] * 400
            + ["No-show"] * 100
            + ["Cancelled"] * CANCELLED_COUNT
        )
        rng.shuffle(statuses)
        return statuses

    @staticmethod
    def seed_database(
        db_path: str | Path,
        seed: int = DEFAULT_SEED,
        reset: bool = False,
    ) -> dict[str, int]:
        """Create the deterministic 12-week synthetic semester dataset."""
        database_path = Path(db_path)
        rng = random.Random(seed)
        connection = Seeder._prepare_database(database_path, reset)
        try:
            Seeder._insert_lookups_and_resources(connection)
            session_slots_by_resource = Seeder._insert_session_slots(connection)
            bookable_user_ids = Seeder._insert_users(connection, rng)
            Seeder._insert_special_resource_access(connection)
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
                for row in connection.execute("SELECT course_id FROM course ORDER BY course_id")
            ]
            course_booking_target = 120
            resources = Seeder._booking_resource_ids(connection)
            special_access_users: dict[int, set[int]] = {}
            for row in connection.execute(
                """
                SELECT resource.resource_id, access.user_id
                FROM resources resource
                JOIN special_resource_access access
                  ON access.department_id = resource.department_id
                """
            ):
                special_access_users.setdefault(row["resource_id"], set()).add(row["user_id"])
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
                resource_id for resource_id in resources[:10] for _ in range(266)
            ]
            remaining_active = BOOKING_COUNT - CANCELLED_COUNT - len(resource_assignments)
            remaining_resources = resources[10:]
            resource_assignments.extend(
                remaining_resources[index % len(remaining_resources)]
                for index in range(remaining_active)
            )
            resource_assignments.extend(rng.choice(resources) for _ in range(CANCELLED_COUNT))
            statuses = Seeder._booking_statuses(rng)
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
                    cancelled_status_id if status == "Cancelled" else active_status_ids[status]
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
                        booking_date, start_time, end_time = Seeder._choose_slot(rng)
                        slot_id = None
                    if slot_id is not None and status != "Cancelled" and slot_id in course_slots:
                        continue  # a course booking takes the whole slot
                    if status == "Cancelled" or not Seeder._has_active_conflict(
                        connection, resource_id, booking_date, start_time, end_time, slot_id
                    ):
                        break
                else:
                    raise RuntimeError(
                        "Could not find a conflict-free slot after 1000 attempts "
                        f"for resource {resource_id}"
                    )

                user_id = rng.choice(bookable_user_ids)
                if resource_id in special_access_users and user_id not in staff_user_id_set:
                    allowed_users = special_access_users[resource_id]
                    if user_id not in allowed_users:
                        user_id = rng.choice(sorted(allowed_users))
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

                booking_start = datetime.combine(booking_date, time.fromisoformat(start_time))
                created_at = booking_start - timedelta(days=rng.randint(1, 30))
                updated_at = (
                    datetime.combine(booking_date, time.fromisoformat(end_time))
                    if status in ("Attended", "No-show")
                    else created_at
                )
                cancelled_at = None
                if status == "Cancelled":
                    seconds_before_booking = int((booking_start - created_at).total_seconds())
                    cancelled_at = created_at + timedelta(
                        seconds=rng.randrange(seconds_before_booking)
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
            Database.check_foreign_keys(connection)
            return {
                "departments": len(DEPARTMENTS) + len(SPECIAL_DEPARTMENTS),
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

    @staticmethod
    def main() -> None:
        parser = argparse.ArgumentParser(description="Create deterministic synthetic booking data.")
        parser.add_argument("--db", type=Path, default=Path("data/bookings.db"))
        parser.add_argument("--reset", action="store_true")
        parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
        args = parser.parse_args()

        counts = Seeder.seed_database(args.db, seed=args.seed, reset=args.reset)
        print(
            f"Seeded {counts['bookings']} bookings "
            f"({counts['cancelled_bookings']} cancelled) into {args.db}."
        )


if __name__ == "__main__":
    Seeder.main()
