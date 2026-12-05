import importlib
import sqlite3
from pathlib import Path

import pytest

from repositories.database import Database


def test_default_database_path_is_under_data(monkeypatch):
    import config

    monkeypatch.delenv("BOOKING_DB_PATH", raising=False)
    monkeypatch.setattr(config, "DB_PATH", config.DB_PATH)
    importlib.reload(config)

    assert config.DB_PATH == config.PROJECT_ROOT / "data" / "bookings.db"


EXPECTED_TABLES = {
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

LEGACY_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE departments (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE courses (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    department_id INTEGER NOT NULL,
    UNIQUE (id, department_id),
    FOREIGN KEY (department_id) REFERENCES departments (id) ON DELETE RESTRICT
);

CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    user_type TEXT NOT NULL,
    institutional_id TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    department_id INTEGER NOT NULL,
    course_id INTEGER,
    FOREIGN KEY (department_id) REFERENCES departments (id) ON DELETE RESTRICT,
    FOREIGN KEY (course_id, department_id)
        REFERENCES courses (id, department_id) ON DELETE RESTRICT
);

CREATE TABLE resource_types (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE resources (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    resource_type_id INTEGER NOT NULL,
    capacity INTEGER NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (resource_type_id)
        REFERENCES resource_types (id) ON DELETE RESTRICT
);

CREATE TABLE booking_statuses (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE bookings (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    resource_id INTEGER NOT NULL,
    booking_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    status_id INTEGER NOT NULL,
    reason TEXT,
    created_at TEXT,
    updated_at TEXT,
    cancelled_at TEXT,
    approved_by INTEGER,
    course_id INTEGER,
    slot_id INTEGER,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
    FOREIGN KEY (resource_id) REFERENCES resources (id) ON DELETE RESTRICT,
    FOREIGN KEY (status_id) REFERENCES booking_statuses (id) ON DELETE RESTRICT
);

CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY,
    actor_user_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    booking_id INTEGER,
    created_at TEXT
);
"""


@pytest.fixture
def connection():
    connection = sqlite3.connect(":memory:")
    Database(Path(":memory:")).initialize(connection)
    yield connection
    connection.close()


def _insert_booking_prerequisites(connection):
    connection.execute(
        "INSERT INTO department (department_name) VALUES (?)",
        ("Engineering",),
    )
    department_id = connection.execute(
        "SELECT department_id FROM department WHERE department_name = ?",
        ("Engineering",),
    ).fetchone()[0]
    connection.execute(
        """
        INSERT INTO users (
            department_id,
            user_institutional_id,
            user_display_name,
            user_email,
            user_phone,
            user_type
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            department_id,
            "STU000001",
            "Test Student",
            "test.student@example.edu",
            "07123000000",
            "Student",
        ),
    )
    user_id = connection.execute(
        "SELECT user_id FROM users WHERE user_institutional_id = ?",
        ("STU000001",),
    ).fetchone()[0]
    resource_type_id = connection.execute(
        "SELECT resource_type_id FROM resource_type WHERE resource_type_name = ?",
        ("Study Room",),
    ).fetchone()[0]
    connection.execute(
        """
        INSERT INTO locations (location_name, location_type, floor, room_num, step_free_access)
        VALUES (?, ?, ?, ?, ?)
        """,
        ("Main Library", "Room", 1, "L101", 1),
    )
    location_id = connection.execute(
        "SELECT location_id FROM locations WHERE room_num = ?",
        ("L101",),
    ).fetchone()[0]
    connection.execute(
        """
        INSERT INTO resources (
            location_id,
            resource_type_id,
            department_id,
            name,
            capacity,
            open_time,
            close_time
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (location_id, resource_type_id, department_id, "Room 1", 4, "09:00", "18:00"),
    )
    resource_id = connection.execute(
        "SELECT resource_id FROM resources WHERE name = ?",
        ("Room 1",),
    ).fetchone()[0]
    status_id = connection.execute(
        "SELECT booking_status_id FROM booking_statuses WHERE booking_status_text = ?",
        ("Booked",),
    ).fetchone()[0]
    return user_id, resource_id, status_id


def _insert_booking(
    connection,
    user_id,
    resource_id,
    status_id,
    start_time,
    end_time,
):
    cursor = connection.execute(
        """
        INSERT INTO bookings (
            user_id, booking_date, start_time, end_time, booking_status_id, booking_reason
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            "2026-04-15",
            start_time,
            end_time,
            status_id,
            "Study",
        ),
    )
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, ?)",
        (cursor.lastrowid, resource_id, 1),
    )


def test_initializes_fresh_in_memory_database(connection):
    assert (
        connection.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type = ? AND name = ?",
            ("table", "bookings"),
        ).fetchone()[0]
        == 1
    )


def test_schema_creates_every_documented_table(connection):
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = ?",
            ("table",),
        )
    }

    assert EXPECTED_TABLES <= tables


def test_resource_type_rejects_unsupported_values(connection):
    with pytest.raises(sqlite3.IntegrityError, match="resource_type_name IN"):
        connection.execute(
            "INSERT INTO resource_type (resource_type_name, resource_max_capacity) VALUES (?, ?)",
            ("Quiet Pod", 4),
        )


def test_user_type_rejects_unsupported_values(connection):
    connection.execute("INSERT INTO department (department_name) VALUES (?)", ("Engineering",))
    department_id = connection.execute(
        "SELECT department_id FROM department WHERE department_name = ?",
        ("Engineering",),
    ).fetchone()[0]

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            INSERT INTO users (
                department_id, user_institutional_id, user_display_name,
                user_email, user_type
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                department_id,
                "STU000001",
                "Invalid User",
                "invalid@example.edu",
                "Tutor",
            ),
        )


def test_get_connection_enforces_foreign_keys(tmp_path: Path):
    connection = Database(tmp_path / "foreign-keys.sqlite3").connect()
    try:
        Database(Path(":memory:")).initialize(connection)
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("SELECT 1 AS enabled").fetchone()["enabled"] == 1
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO course (course_name, department_id) VALUES (?, ?)",
                ("Test Course", 999),
            )
    finally:
        connection.close()


@pytest.mark.parametrize(
    ("start_time", "end_time"),
    [("10:00", "10:00"), ("11:00", "10:00")],
)
def test_booking_end_time_must_be_after_start_time(connection, start_time, end_time):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)

    with pytest.raises(sqlite3.IntegrityError):
        _insert_booking(connection, user_id, resource_id, status_id, start_time, end_time)


def test_booking_statuses_contain_exactly_the_agreed_values(connection):
    statuses = {
        row[0] for row in connection.execute("SELECT booking_status_text FROM booking_statuses")
    }

    assert statuses == {"Booked", "Cancelled", "Attended", "No-show"}


def test_session_slot_unique_constraint_rejects_duplicate_resource_interval(connection):
    _, resource_id, _ = _insert_booking_prerequisites(connection)
    connection.execute(
        """
        INSERT INTO session_slot (resource_id, session_date, start_time, end_time, max_attendees)
        VALUES (?, ?, ?, ?, ?)
        """,
        (resource_id, "2026-04-15", "09:00", "10:00", 4),
    )

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            INSERT INTO session_slot (resource_id, session_date, start_time, end_time, max_attendees)
            VALUES (?, ?, ?, ?, ?)
            """,
            (resource_id, "2026-04-15", "09:00", "10:00", 4),
        )


def test_migrate_database_upgrades_legacy_schema_and_data():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(LEGACY_SCHEMA_SQL)
    connection.execute("INSERT INTO departments (id, name) VALUES (1, 'Engineering')")
    connection.execute(
        "INSERT INTO courses (id, code, name, department_id) VALUES (1, 'ENG101', 'Engineering Design', 1)"
    )
    connection.execute(
        """
        INSERT INTO users (id, user_type, institutional_id, display_name, department_id, course_id)
        VALUES (1, 'Student', 'STU000001', 'Student One', 1, 1)
        """
    )
    connection.execute("INSERT INTO resource_types (id, name) VALUES (1, 'Study Room')")
    connection.execute(
        "INSERT INTO resources (id, name, resource_type_id, capacity, is_active) VALUES (1, 'Room 1', 1, 4, 1)"
    )
    connection.execute("INSERT INTO booking_statuses (id, name) VALUES (1, 'Booked')")
    connection.execute(
        """
        INSERT INTO bookings (
            id, user_id, resource_id, booking_date, start_time, end_time, status_id,
            reason, created_at, updated_at
        )
        VALUES (1, 1, 1, '2026-04-15', '09:00', '10:00', 1, 'Study', '2026-04-14 09:00:00', '2026-04-14 09:00:00')
        """
    )
    connection.execute(
        "INSERT INTO audit_log (id, actor_user_id, action, booking_id, created_at) VALUES (1, 1, 'CREATE', 1, '2026-04-14 09:00:00')"
    )

    assert Database(Path(":memory:")).migrate(connection) is True

    tables = {
        row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert EXPECTED_TABLES <= tables
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 3

    migrated = connection.execute(
        """
        SELECT
            u.user_email,
            b.booking_reason,
            br.resource_id,
            s.booking_status_text,
            a.changed_at
        FROM bookings b
        JOIN users u ON u.user_id = b.user_id
        JOIN booking_resource br ON br.booking_id = b.booking_id
        JOIN booking_statuses s ON s.booking_status_id = b.booking_status_id
        JOIN audit_log a ON a.booking_id = b.booking_id
        WHERE b.booking_id = 1
        """
    ).fetchone()
    assert migrated["user_email"] == "legacy_stu000001@example.invalid"
    assert migrated["booking_reason"] == "Study"
    assert migrated["resource_id"] == 1
    assert migrated["booking_status_text"] == "Booked"
    assert migrated["changed_at"] == "2026-04-14 09:00:00"

    connection.close()


def test_v5_to_v6_migration_preserves_demo_and_registered_accounts():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE department (
            department_id INTEGER PRIMARY KEY,
            department_name TEXT NOT NULL UNIQUE
        );
        CREATE TABLE course (
            course_id INTEGER PRIMARY KEY,
            course_name TEXT NOT NULL,
            department_id INTEGER NOT NULL REFERENCES department(department_id)
        );
        CREATE TABLE users (
            user_id INTEGER PRIMARY KEY,
            department_id INTEGER NOT NULL REFERENCES department(department_id),
            user_institutional_id TEXT NOT NULL UNIQUE,
            user_display_name TEXT NOT NULL,
            user_email TEXT NOT NULL UNIQUE,
            user_phone TEXT,
            user_type TEXT NOT NULL,
            course_id INTEGER REFERENCES course(course_id),
            password_hash TEXT,
            student_id TEXT UNIQUE
        );
        CREATE TABLE bookings (
            booking_id INTEGER PRIMARY KEY,
            booking_date TEXT,
            start_time TEXT,
            end_time TEXT,
            booking_status_id INTEGER,
            user_id INTEGER,
            course_id INTEGER,
            slot_id INTEGER,
            booked_for_user_id INTEGER
        );
        CREATE TABLE booking_statuses (
            booking_status_id INTEGER PRIMARY KEY,
            booking_status_text TEXT
        );
        CREATE TABLE audit_log (
            id INTEGER PRIMARY KEY,
            actor_user_id INTEGER,
            action TEXT,
            booking_id INTEGER,
            change_summary TEXT,
            subject_student_id TEXT,
            changed_at TEXT
        );
        CREATE TABLE warwick_students (
            student_id TEXT PRIMARY KEY,
            email TEXT NOT NULL,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            department_code TEXT NOT NULL,
            course_code TEXT NOT NULL,
            year_of_study INTEGER NOT NULL,
            enrolment_status TEXT NOT NULL,
            department_id INTEGER NOT NULL,
            course_id INTEGER NOT NULL
        );
        CREATE TABLE auth_login_attempts (
            student_id TEXT PRIMARY KEY,
            failed_attempts INTEGER NOT NULL,
            locked_until TEXT
        );
        INSERT INTO department VALUES (1, 'Engineering');
        INSERT INTO course VALUES (1, 'Engineering Design', 1);
        INSERT INTO warwick_students VALUES (
            '1234567', 'student@warwick.ac.uk', 'Test', 'Student',
            'ENGR', 'ENGR01', 2, 'current', 1, 1
        );
        INSERT INTO users VALUES (
            1, 1, '1234567', 'Test Student', 'student@warwick.ac.uk',
            NULL, 'Student', 1, 'existing-hash', '1234567'
        );
        INSERT INTO users VALUES (
            2, 1, 'STF000001', 'Demo Staff', 'demo-staff@example.invalid',
            NULL, 'Staff', NULL, NULL, NULL
        );
        INSERT INTO auth_login_attempts VALUES ('1234567', 2, NULL);
        PRAGMA user_version = 5;
        """
    )

    migration_path = (
        Path(__file__).parents[2] / "src" / "repositories" / "migrations" / "v5_to_v6.sql"
    )
    connection.executescript(migration_path.read_text(encoding="utf-8"))
    Database.check_foreign_keys(connection)

    registered = connection.execute(
        """
        SELECT user_type, warwick_person_id, student_id
        FROM users WHERE user_id = 1
        """
    ).fetchone()
    demo = connection.execute(
        "SELECT user_institutional_id, password_hash FROM users WHERE user_id = 2"
    ).fetchone()
    directory = connection.execute(
        "SELECT role, active FROM warwick_people WHERE institutional_id = '1234567'"
    ).fetchone()

    assert connection.execute("PRAGMA user_version").fetchone()[0] == 6
    assert tuple(registered) == ("Student", "1234567", "1234567")
    assert tuple(demo) == ("STF000001", None)
    assert tuple(directory) == ("Student", 1)
    assert (
        connection.execute("SELECT institutional_id FROM auth_login_attempts").fetchone()[0]
        == "1234567"
    )
    connection.close()


def test_v6_to_v9_migrations_preserve_rows_and_allow_null_resource_department(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    _insert_booking(connection, user_id, resource_id, status_id, "09:00", "10:00")
    connection.commit()

    before = connection.execute(
        """
        SELECT resource_id, location_id, resource_type_id, department_id, name,
               is_active, capacity, weekday_open, weekend_open, open_time, close_time
        FROM resources ORDER BY resource_id
        """
    ).fetchall()
    connection.execute("DROP TRIGGER IF EXISTS special_resource_access_requires_student")
    connection.execute(
        "DROP TRIGGER IF EXISTS special_resource_access_requires_student_update"
    )
    connection.execute("DROP TABLE IF EXISTS special_resource_access")
    connection.execute("DROP TABLE IF EXISTS special_resource_access_requests")
    connection.execute("DROP INDEX idx_bookings_booking_code")
    connection.execute("ALTER TABLE bookings DROP COLUMN booking_code")
    connection.execute("PRAGMA user_version = 6")
    connection.commit()

    database = Database(Path(":memory:"))
    assert database.migrate(connection) is True
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 7
    assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1
    assert connection.execute("SELECT COUNT(*) FROM booking_resource").fetchone()[0] == 1
    assert connection.execute(
        """
        SELECT COUNT(*)
        FROM sqlite_master
        WHERE type = 'trigger'
          AND name IN (
              'special_resource_access_requires_student',
              'special_resource_access_requires_student_update'
          )
        """
    ).fetchone()[0] == 2
    assert connection.execute(
        """
        SELECT COUNT(*)
        FROM pragma_foreign_key_list('special_resource_access')
        """
    ).fetchone()[0] == 2
    migration_v6_path = (
        Path(__file__).parents[2] / "src" / "repositories" / "migrations" / "v6_to_v7.sql"
    )
    connection.executescript(migration_v6_path.read_text(encoding="utf-8"))
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 7
    assert connection.execute(
        """
        SELECT COUNT(*)
        FROM sqlite_master
        WHERE type = 'view'
          AND name IN (
              'booking_report', 'seminar_analytics_report', 'seminar_analytics_masked',
              'booking_export', 'bookings_needing_attention', 'bookings_without_resource'
          )
        """
    ).fetchone()[0] == 6
    Database.check_foreign_keys(connection)

    assert database.migrate(connection) is True
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 8
    assert database.migrate(connection) is True
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 9
    assert database.migrate(connection) is False

    migration_path = (
        Path(__file__).parents[2] / "src" / "repositories" / "migrations" / "v7_to_v8.sql"
    )
    migration_sql = migration_path.read_text(encoding="utf-8")
    # Reapplying the migration must preserve its rows and the rebuilt schema.
    connection.executescript(migration_sql)
    connection.executescript(migration_sql)
    after = connection.execute(
        """
        SELECT resource_id, location_id, resource_type_id, department_id, name,
               is_active, capacity, weekday_open, weekend_open, open_time, close_time
        FROM resources ORDER BY resource_id
        """
    ).fetchall()
    assert [tuple(row) for row in after] == [tuple(row) for row in before]
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 8
    assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1
    assert connection.execute("SELECT COUNT(*) FROM booking_resource").fetchone()[0] == 1
    department_column = next(
        row
        for row in connection.execute("PRAGMA table_info(resources)")
        if row[1] == "department_id"
    )
    assert department_column[3] == 0

    connection.execute(
        """
        INSERT INTO locations (location_name, location_type, floor, room_num, step_free_access)
        VALUES ('Main Library', 'Room', 1, 'L102', 1)
        """
    )
    connection.execute(
        """
        INSERT INTO resources (
            location_id, resource_type_id, department_id, name, capacity, open_time, close_time
        )
        VALUES (
            (SELECT location_id FROM locations WHERE room_num = 'L102'),
            (SELECT resource_type_id FROM resource_type WHERE resource_type_name = 'Study Room'),
            NULL, 'Unassigned Study Room', 4, '09:00', '18:00'
        )
        """
    )
    assert connection.execute(
        "SELECT department_id FROM resources WHERE name = 'Unassigned Study Room'"
    ).fetchone()[0] is None

    connection.executescript(migration_sql)
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 8
    assert connection.execute("SELECT COUNT(*) FROM resources").fetchone()[0] == 2
    assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1
    assert connection.execute(
        """
        SELECT COUNT(*)
        FROM sqlite_master
        WHERE type = 'index'
          AND name IN (
              'idx_resources_location', 'idx_resources_type', 'idx_resources_department'
          )
        """
    ).fetchone()[0] == 3
    assert connection.execute(
        """
        SELECT COUNT(*)
        FROM sqlite_master
        WHERE type = 'trigger'
          AND name IN (
              'resources_capacity_within_type_insert',
              'resources_capacity_within_type_update'
          )
        """
    ).fetchone()[0] == 2
    assert connection.execute(
        "SELECT COUNT(*) FROM pragma_foreign_key_list('resources')"
    ).fetchone()[0] == 3
    assert connection.execute(
        "SELECT COUNT(*) FROM pragma_foreign_key_list('booking_resource')"
    ).fetchone()[0] == 2
    assert connection.execute(
        "SELECT COUNT(*) FROM pragma_foreign_key_list('session_slot')"
    ).fetchone()[0] >= 1
    Database.check_foreign_keys(connection)


def test_overlap_trigger_rejects_overlap_and_allows_adjacent_booking(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    _insert_booking(connection, user_id, resource_id, status_id, "09:00", "10:00")

    with pytest.raises(sqlite3.IntegrityError, match="booking_conflict"):
        _insert_booking(connection, user_id, resource_id, status_id, "09:30", "10:30")

    _insert_booking(connection, user_id, resource_id, status_id, "10:00", "11:00")


def test_overlap_trigger_on_update_rejects_conflicting_time_change(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    _insert_booking(connection, user_id, resource_id, status_id, "09:00", "10:00")
    _insert_booking(connection, user_id, resource_id, status_id, "10:00", "11:00")

    second_booking_id = connection.execute(
        """
        SELECT booking_id
        FROM bookings
        WHERE start_time = ? AND end_time = ?
        ORDER BY booking_id DESC
        LIMIT 1
        """,
        ("10:00", "11:00"),
    ).fetchone()[0]

    with pytest.raises(sqlite3.IntegrityError, match="booking_conflict"):
        connection.execute(
            """
            UPDATE bookings
            SET start_time = ?, end_time = ?
            WHERE booking_id = ?
            """,
            ("09:30", "10:30", second_booking_id),
        )


def test_course_booking_requires_staff_on_insert(connection):
    student_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    department_id = connection.execute(
        "SELECT department_id FROM users WHERE user_id = ?",
        (student_id,),
    ).fetchone()[0]
    connection.execute(
        "INSERT INTO course (course_name, department_id) VALUES (?, ?)",
        ("Seminar Course", department_id),
    )
    course_id = connection.execute(
        "SELECT course_id FROM course WHERE course_name = ?",
        ("Seminar Course",),
    ).fetchone()[0]
    connection.execute(
        """
        INSERT INTO users (
            department_id,
            user_institutional_id,
            user_display_name,
            user_email,
            user_phone,
            user_type
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            department_id,
            "STF999999",
            "Test Staff",
            "test.staff@example.edu",
            "07234000000",
            "Staff",
        ),
    )
    staff_id = connection.execute(
        "SELECT user_id FROM users WHERE user_institutional_id = ?",
        ("STF999999",),
    ).fetchone()[0]

    with pytest.raises(
        sqlite3.IntegrityError,
        match="course_booking_requires_staff",
    ):
        connection.execute(
            """
            INSERT INTO bookings (
                user_id,
                booking_date,
                start_time,
                end_time,
                booking_status_id,
                booking_reason,
                course_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student_id,
                "2026-04-15",
                "11:00",
                "12:00",
                status_id,
                "Seminar",
                course_id,
            ),
        )

    cursor = connection.execute(
        """
        INSERT INTO bookings (
            user_id,
            booking_date,
            start_time,
            end_time,
            booking_status_id,
            booking_reason,
            course_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            staff_id,
            "2026-04-15",
            "12:00",
            "13:00",
            status_id,
            "Seminar",
            course_id,
        ),
    )
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, ?)",
        (cursor.lastrowid, resource_id, 1),
    )


def test_course_booking_requires_staff_on_update(connection):
    student_id, _, status_id = _insert_booking_prerequisites(connection)
    department_id = connection.execute(
        "SELECT department_id FROM users WHERE user_id = ?",
        (student_id,),
    ).fetchone()[0]
    connection.execute(
        "INSERT INTO course (course_name, department_id) VALUES (?, ?)",
        ("Update Course", department_id),
    )
    course_id = connection.execute(
        "SELECT course_id FROM course WHERE course_name = ?",
        ("Update Course",),
    ).fetchone()[0]

    booking_id = connection.execute(
        """
        INSERT INTO bookings (
            user_id,
            booking_date,
            start_time,
            end_time,
            booking_status_id,
            booking_reason
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            student_id,
            "2026-04-16",
            "14:00",
            "15:00",
            status_id,
            "Study",
        ),
    ).lastrowid

    with pytest.raises(
        sqlite3.IntegrityError,
        match="course_booking_requires_staff",
    ):
        connection.execute(
            "UPDATE bookings SET course_id = ? WHERE booking_id = ?",
            (course_id, booking_id),
        )


def test_booking_report_labels_personal_and_course_bookings(connection):
    student_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    department_id = connection.execute(
        "SELECT department_id FROM users WHERE user_id = ?",
        (student_id,),
    ).fetchone()[0]
    connection.execute(
        "INSERT INTO course (course_name, department_id) VALUES (?, ?)",
        ("Report Course", department_id),
    )
    course_id = connection.execute(
        "SELECT course_id FROM course WHERE course_name = ?",
        ("Report Course",),
    ).fetchone()[0]
    connection.execute(
        """
        INSERT INTO users (
            department_id,
            user_institutional_id,
            user_display_name,
            user_email,
            user_phone,
            user_type
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            department_id,
            "STF888888",
            "Report Staff",
            "report.staff@example.edu",
            "07234000001",
            "Staff",
        ),
    )
    staff_id = connection.execute(
        "SELECT user_id FROM users WHERE user_institutional_id = ?",
        ("STF888888",),
    ).fetchone()[0]

    personal_booking_id = connection.execute(
        """
        INSERT INTO bookings (
            user_id,
            booking_date,
            start_time,
            end_time,
            booking_status_id,
            booking_reason
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            student_id,
            "2026-04-17",
            "09:00",
            "10:00",
            status_id,
            "Personal Study",
        ),
    ).lastrowid
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, ?)",
        (personal_booking_id, resource_id, 1),
    )

    course_booking_id = connection.execute(
        """
        INSERT INTO bookings (
            user_id,
            booking_date,
            start_time,
            end_time,
            booking_status_id,
            booking_reason,
            course_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            staff_id,
            "2026-04-17",
            "10:00",
            "11:00",
            status_id,
            "Course Seminar",
            course_id,
        ),
    ).lastrowid
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, ?)",
        (course_booking_id, resource_id, 1),
    )

    rows = connection.execute(
        """
        SELECT booking_id, booking_scope, booked_for_course
        FROM booking_report
        WHERE booking_id IN (?, ?)
        ORDER BY booking_id
        """,
        (personal_booking_id, course_booking_id),
    ).fetchall()

    assert rows[0][1] == "Personal"
    assert rows[0][2] is None
    assert rows[1][1] == "Course"
    assert rows[1][2] == "Report Course"


def test_seminar_analytics_report_aggregates_course_bookings(connection):
    student_id, resource_id, _ = _insert_booking_prerequisites(connection)
    department_id = connection.execute(
        "SELECT department_id FROM users WHERE user_id = ?",
        (student_id,),
    ).fetchone()[0]
    connection.execute(
        "INSERT INTO course (course_name, department_id) VALUES (?, ?)",
        ("Analytics Course", department_id),
    )
    course_id = connection.execute(
        "SELECT course_id FROM course WHERE course_name = ?",
        ("Analytics Course",),
    ).fetchone()[0]
    connection.execute(
        """
        INSERT INTO users (
            department_id,
            user_institutional_id,
            user_display_name,
            user_email,
            user_phone,
            user_type
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            department_id,
            "STF777777",
            "Analytics Staff",
            "analytics.staff@example.edu",
            "07234000002",
            "Staff",
        ),
    )
    staff_id = connection.execute(
        "SELECT user_id FROM users WHERE user_institutional_id = ?",
        ("STF777777",),
    ).fetchone()[0]
    booked_status_id = connection.execute(
        "SELECT booking_status_id FROM booking_statuses WHERE booking_status_text = ?",
        ("Booked",),
    ).fetchone()[0]
    cancelled_status_id = connection.execute(
        "SELECT booking_status_id FROM booking_statuses WHERE booking_status_text = ?",
        ("Cancelled",),
    ).fetchone()[0]

    first_booking_id = connection.execute(
        """
        INSERT INTO bookings (
            user_id,
            booking_date,
            start_time,
            end_time,
            booking_status_id,
            booking_reason,
            course_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            staff_id,
            "2026-04-20",
            "09:00",
            "10:00",
            booked_status_id,
            "Seminar One",
            course_id,
        ),
    ).lastrowid
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, ?)",
        (first_booking_id, resource_id, 1),
    )

    second_booking_id = connection.execute(
        """
        INSERT INTO bookings (
            user_id,
            booking_date,
            start_time,
            end_time,
            booking_status_id,
            booking_reason,
            course_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            staff_id,
            "2026-04-21",
            "10:00",
            "12:00",
            cancelled_status_id,
            "Seminar Two",
            course_id,
        ),
    ).lastrowid
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, ?)",
        (second_booking_id, resource_id, 1),
    )

    analytics_row = connection.execute(
        """
        SELECT
            total_bookings,
            booked_count,
            cancelled_count,
            attended_count,
            no_show_count,
            total_booked_minutes,
            slot_linked_count,
            distinct_resource_count
        FROM seminar_analytics_report
        WHERE course_id = ?
        """,
        (course_id,),
    ).fetchone()

    assert analytics_row[0] == 2
    assert analytics_row[1] == 1
    assert analytics_row[2] == 1
    assert analytics_row[3] == 0
    assert analytics_row[4] == 0
    assert analytics_row[5] == 60  # cancelled minutes excluded
    assert analytics_row[6] == 0
    assert analytics_row[7] == 1


def _insert_slot(connection, resource_id, max_attendees=2, start="09:00", end="10:00"):
    return connection.execute(
        """
        INSERT INTO session_slot (resource_id, session_date, start_time, end_time, max_attendees)
        VALUES (?, ?, ?, ?, ?)
        """,
        (resource_id, "2026-04-15", start, end, max_attendees),
    ).lastrowid


def _insert_slot_booking(
    connection, user_id, resource_id, status_id, slot_id, start="09:00", end="10:00"
):
    cursor = connection.execute(
        """
        INSERT INTO bookings (
            user_id, booking_date, start_time, end_time, booking_status_id, slot_id
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user_id, "2026-04-15", start, end, status_id, slot_id),
    )
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 1)",
        (cursor.lastrowid, resource_id),
    )
    return cursor.lastrowid


def _insert_extra_user(connection, number):
    department_id = connection.execute("SELECT department_id FROM department").fetchone()[0]
    return connection.execute(
        """
        INSERT INTO users (
            department_id, user_institutional_id, user_display_name, user_email, user_type
        )
        VALUES (?, ?, ?, ?, 'Student')
        """,
        (department_id, f"STU9{number:05d}", f"Extra {number}", f"extra{number}@example.edu"),
    ).lastrowid


def test_session_slot_allows_multiple_attendees_up_to_capacity(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    slot_id = _insert_slot(connection, resource_id, max_attendees=2)
    second_user = _insert_extra_user(connection, 1)
    third_user = _insert_extra_user(connection, 2)

    _insert_slot_booking(connection, user_id, resource_id, status_id, slot_id)
    _insert_slot_booking(connection, second_user, resource_id, status_id, slot_id)

    with pytest.raises(sqlite3.IntegrityError, match="slot_full"):
        _insert_slot_booking(connection, third_user, resource_id, status_id, slot_id)


def test_cancelled_slot_booking_frees_a_seat(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    slot_id = _insert_slot(connection, resource_id, max_attendees=1)
    second_user = _insert_extra_user(connection, 1)
    cancelled_id = connection.execute(
        "SELECT booking_status_id FROM booking_statuses WHERE booking_status_text = 'Cancelled'"
    ).fetchone()[0]

    booking_id = _insert_slot_booking(connection, user_id, resource_id, status_id, slot_id)
    with pytest.raises(sqlite3.IntegrityError, match="slot_full"):
        _insert_slot_booking(connection, second_user, resource_id, status_id, slot_id)

    connection.execute(
        "UPDATE bookings SET booking_status_id = ? WHERE booking_id = ?",
        (cancelled_id, booking_id),
    )
    _insert_slot_booking(connection, second_user, resource_id, status_id, slot_id)


def test_moving_booking_into_a_full_slot_is_rejected(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    full_slot = _insert_slot(connection, resource_id, max_attendees=1)
    other_slot = _insert_slot(connection, resource_id, start="10:00", end="11:00")
    second_user = _insert_extra_user(connection, 1)

    _insert_slot_booking(connection, user_id, resource_id, status_id, full_slot)
    moving = _insert_slot_booking(
        connection, second_user, resource_id, status_id, other_slot, "10:00", "11:00"
    )

    with pytest.raises(sqlite3.IntegrityError, match="slot_full"):
        connection.execute(
            """
            UPDATE bookings
            SET slot_id = ?, start_time = '09:00', end_time = '10:00'
            WHERE booking_id = ?
            """,
            (full_slot, moving),
        )


def test_same_user_cannot_attend_a_slot_twice(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    slot_id = _insert_slot(connection, resource_id, max_attendees=5)

    _insert_slot_booking(connection, user_id, resource_id, status_id, slot_id)
    with pytest.raises(sqlite3.IntegrityError, match="slot_duplicate_attendee"):
        _insert_slot_booking(connection, user_id, resource_id, status_id, slot_id)


def test_slot_booking_must_match_slot_time_and_resource(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    slot_id = _insert_slot(connection, resource_id)

    with pytest.raises(sqlite3.IntegrityError, match="slot_mismatch"):
        _insert_slot_booking(
            connection, user_id, resource_id, status_id, slot_id, start="09:30", end="10:30"
        )

    location_id = connection.execute("SELECT location_id FROM locations").fetchone()[0]
    other_resource = connection.execute(
        """
        INSERT INTO resources (
            location_id, resource_type_id, department_id, name, capacity, open_time, close_time
        )
        SELECT location_id, resource_type_id, department_id, 'Room 2', 4, '09:00', '18:00'
        FROM resources LIMIT 1
        """
    ).lastrowid
    with pytest.raises(sqlite3.IntegrityError, match="slot_mismatch"):
        _insert_slot_booking(connection, user_id, other_resource, status_id, slot_id)


def test_slot_attendees_still_conflict_with_adhoc_bookings(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    slot_id = _insert_slot(connection, resource_id)
    _insert_slot_booking(connection, user_id, resource_id, status_id, slot_id)

    with pytest.raises(sqlite3.IntegrityError, match="booking_conflict"):
        _insert_booking(connection, user_id, resource_id, status_id, "09:00", "10:00")


def _status_id(connection, text):
    return connection.execute(
        "SELECT booking_status_id FROM booking_statuses WHERE booking_status_text = ?",
        (text,),
    ).fetchone()[0]


def _booking_id(
    connection, user_id, resource_id, status_id, date="2026-04-15", start="09:00", end="10:00"
):
    booking_id = connection.execute(
        """
        INSERT INTO bookings (user_id, booking_date, start_time, end_time, booking_status_id)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, date, start, end, status_id),
    ).lastrowid
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 1)",
        (booking_id, resource_id),
    )
    return booking_id


def _insert_second_resource(connection):
    return connection.execute(
        """
        INSERT INTO resources (
            location_id, resource_type_id, department_id, name, capacity, open_time, close_time
        )
        SELECT location_id, resource_type_id, department_id, 'Room 2', 4, '09:00', '18:00'
        FROM resources LIMIT 1
        """
    ).lastrowid


def test_moving_booking_to_another_resource_checks_conflicts(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    other_resource = _insert_second_resource(connection)
    _booking_id(connection, user_id, resource_id, status_id)
    moving = _booking_id(connection, user_id, other_resource, status_id)

    with pytest.raises(sqlite3.IntegrityError, match="booking_conflict"):
        connection.execute(
            "UPDATE booking_resource SET resource_id = ? WHERE booking_id = ?",
            (resource_id, moving),
        )


@pytest.mark.parametrize("terminal", ["Cancelled", "Attended", "No-show"])
def test_terminal_statuses_cannot_transition(connection, terminal):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    booking_id = _booking_id(connection, user_id, resource_id, _status_id(connection, terminal))

    with pytest.raises(
        sqlite3.IntegrityError, match="invalid_status_transition|cancelled_at_requires_cancelled"
    ):
        connection.execute(
            "UPDATE bookings SET booking_status_id = ? WHERE booking_id = ?",
            (_status_id(connection, "Booked"), booking_id),
        )


def test_booked_can_be_cancelled_or_attended_on_or_after_its_date(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    cancelled = _booking_id(connection, user_id, resource_id, status_id, start="09:00", end="10:00")
    attended = _booking_id(connection, user_id, resource_id, status_id, start="10:00", end="11:00")

    connection.execute(
        "UPDATE bookings SET booking_status_id = ? WHERE booking_id = ?",
        (_status_id(connection, "Cancelled"), cancelled),
    )
    connection.execute(
        "UPDATE bookings SET booking_status_id = ? WHERE booking_id = ?",
        (_status_id(connection, "Attended"), attended),
    )


def test_future_booking_cannot_be_marked_attended_but_can_be_cancelled(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    booking_id = _booking_id(connection, user_id, resource_id, status_id, date="2099-01-05")

    with pytest.raises(sqlite3.IntegrityError, match="invalid_status_transition"):
        connection.execute(
            "UPDATE bookings SET booking_status_id = ? WHERE booking_id = ?",
            (_status_id(connection, "No-show"), booking_id),
        )
    connection.execute(
        "UPDATE bookings SET booking_status_id = ? WHERE booking_id = ?",
        (_status_id(connection, "Cancelled"), booking_id),
    )


def test_only_cancelled_bookings_can_be_deleted(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    booked = _booking_id(connection, user_id, resource_id, status_id, start="09:00", end="10:00")
    cancelled = _booking_id(
        connection,
        user_id,
        resource_id,
        _status_id(connection, "Cancelled"),
        start="09:00",
        end="10:00",
    )

    with pytest.raises(sqlite3.IntegrityError, match="delete_requires_cancelled"):
        connection.execute("DELETE FROM bookings WHERE booking_id = ?", (booked,))
    connection.execute("DELETE FROM bookings WHERE booking_id = ?", (cancelled,))


@pytest.mark.parametrize(
    ("date", "start", "end"),
    [
        ("2026-04-15", "08:30", "09:30"),  # before opening (09:00)
        ("2026-04-15", "17:30", "18:30"),  # after closing (18:00)
        ("2026-04-18", "10:00", "11:00"),  # Saturday, weekend_open = 0
    ],
)
def test_booking_must_fall_within_resource_opening_hours(connection, date, start, end):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)

    with pytest.raises(sqlite3.IntegrityError, match="resource_closed"):
        _booking_id(connection, user_id, resource_id, status_id, date, start, end)


def test_booking_at_opening_and_closing_boundaries_is_allowed(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    _booking_id(connection, user_id, resource_id, status_id, start="09:00", end="10:00")
    _booking_id(connection, user_id, resource_id, status_id, start="17:00", end="18:00")


def test_inactive_resource_rejects_new_and_moved_bookings(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    booking_id = _booking_id(connection, user_id, resource_id, status_id)
    other_resource = _insert_second_resource(connection)
    connection.execute(
        "UPDATE resources SET is_active = 0 WHERE resource_id = ?", (other_resource,)
    )

    with pytest.raises(sqlite3.IntegrityError, match="resource_closed"):
        _booking_id(connection, user_id, other_resource, status_id, start="11:00", end="12:00")
    with pytest.raises(sqlite3.IntegrityError, match="resource_closed"):
        connection.execute(
            "UPDATE booking_resource SET resource_id = ? WHERE booking_id = ?",
            (other_resource, booking_id),
        )


def test_rescheduling_outside_opening_hours_is_rejected(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    booking_id = _booking_id(connection, user_id, resource_id, status_id)

    with pytest.raises(sqlite3.IntegrityError, match="resource_closed"):
        connection.execute(
            "UPDATE bookings SET start_time = '07:00', end_time = '08:00' WHERE booking_id = ?",
            (booking_id,),
        )


def _insert_course_booking(
    connection, staff_id, resource_id, course_id, status_id, date, start, end
):
    booking_id = connection.execute(
        """
        INSERT INTO bookings (
            user_id, booking_date, start_time, end_time, booking_status_id, course_id
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (staff_id, date, start, end, status_id, course_id),
    ).lastrowid
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 1)",
        (booking_id, resource_id),
    )
    return booking_id


def _course_fixture(connection):
    student_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    department_id = connection.execute("SELECT department_id FROM department").fetchone()[0]
    course_id = connection.execute(
        "INSERT INTO course (course_name, department_id) VALUES ('Course X', ?)",
        (department_id,),
    ).lastrowid
    staff_id = connection.execute(
        """
        INSERT INTO users (
            department_id, user_institutional_id, user_display_name, user_email, user_type
        )
        VALUES (?, 'STF000042', 'Staff 42', 'staff42@example.edu', 'Staff')
        """,
        (department_id,),
    ).lastrowid
    return staff_id, resource_id, course_id, status_id


def test_analytics_view_does_not_double_count_multi_resource_bookings(connection):
    staff_id, resource_id, course_id, status_id = _course_fixture(connection)
    other_resource = _insert_second_resource(connection)
    booking_id = _insert_course_booking(
        connection, staff_id, resource_id, course_id, status_id, "2026-04-20", "09:00", "10:00"
    )
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 1)",
        (booking_id, other_resource),
    )

    row = connection.execute(
        """
        SELECT total_bookings, total_booked_minutes, distinct_resource_count
        FROM seminar_analytics_report WHERE course_id = ?
        """,
        (course_id,),
    ).fetchone()

    assert tuple(row) == (1, 60, 2)


def test_analytics_view_keeps_a_calendar_week_together_across_new_year(connection):
    staff_id, resource_id, course_id, status_id = _course_fixture(connection)
    # Mon 2025-12-29 and Fri 2026-01-02 belong to the same Monday-start week.
    _insert_course_booking(
        connection, staff_id, resource_id, course_id, status_id, "2025-12-29", "09:00", "10:00"
    )
    _insert_course_booking(
        connection, staff_id, resource_id, course_id, status_id, "2026-01-02", "09:00", "10:00"
    )

    rows = connection.execute(
        "SELECT week_start, total_bookings FROM seminar_analytics_report WHERE course_id = ?",
        (course_id,),
    ).fetchall()

    assert [tuple(row) for row in rows] == [("2025-12-29", 2)]


def test_masked_analytics_view_suppresses_groups_under_five_bookings(connection):
    staff_id, resource_id, course_id, status_id = _course_fixture(connection)
    for hour in range(9, 14):
        _insert_course_booking(
            connection,
            staff_id,
            resource_id,
            course_id,
            status_id,
            "2026-04-20",
            f"{hour:02d}:00",
            f"{hour + 1:02d}:00",
        )
    for hour in range(9, 11):
        _insert_course_booking(
            connection,
            staff_id,
            resource_id,
            course_id,
            status_id,
            "2026-04-27",
            f"{hour:02d}:00",
            f"{hour + 1:02d}:00",
        )

    cursor = connection.execute(
        "SELECT * FROM seminar_analytics_masked WHERE course_id = ?", (course_id,)
    )
    columns = [column[0] for column in cursor.description]
    rows = {row[4]: dict(zip(columns, row)) for row in cursor}

    assert rows["2026-04-20"]["total_bookings"] == 5
    assert rows["2026-04-20"]["total_booked_minutes"] == 300
    small = rows["2026-04-27"]
    assert small["total_bookings"] == "suppressed"
    assert small["cancelled_count"] == "suppressed"
    assert small["distinct_resource_count"] == "suppressed"


def test_last_resource_of_a_booking_cannot_be_removed(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    booking_id = _booking_id(connection, user_id, resource_id, status_id)

    with pytest.raises(sqlite3.IntegrityError, match="booking_requires_resource"):
        connection.execute("DELETE FROM booking_resource WHERE booking_id = ?", (booking_id,))


def test_one_of_several_resources_can_be_removed(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    equipment = _insert_second_resource(connection)
    booking_id = _booking_id(connection, user_id, resource_id, status_id)
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 1)",
        (booking_id, equipment),
    )

    connection.execute(
        "DELETE FROM booking_resource WHERE booking_id = ? AND resource_id = ?",
        (booking_id, equipment),
    )
    with pytest.raises(sqlite3.IntegrityError, match="booking_requires_resource"):
        connection.execute("DELETE FROM booking_resource WHERE booking_id = ?", (booking_id,))


def test_deleting_a_cancelled_booking_still_cascades_its_resources(connection):
    user_id, resource_id, _ = _insert_booking_prerequisites(connection)
    booking_id = _booking_id(connection, user_id, resource_id, _status_id(connection, "Cancelled"))

    connection.execute("DELETE FROM bookings WHERE booking_id = ?", (booking_id,))

    assert connection.execute("SELECT COUNT(*) FROM booking_resource").fetchone()[0] == 0


def test_v8_to_v9_migration_creates_access_requests_idempotently(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    _insert_booking(connection, user_id, resource_id, status_id, "09:00", "10:00")
    connection.commit()
    connection.executescript(
        """
        DROP TABLE IF EXISTS special_resource_access_requests;
        DROP INDEX idx_bookings_booking_code;
        ALTER TABLE bookings DROP COLUMN booking_code;
        PRAGMA user_version = 8;
        """
    )

    database = Database(Path(":memory:"))
    assert database.migrate(connection) is True
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 9
    assert connection.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' "
        "AND name = 'special_resource_access_requests'"
    ).fetchone()[0] == 1
    assert connection.execute(
        "SELECT COUNT(*) FROM pragma_foreign_key_list('special_resource_access_requests')"
    ).fetchone()[0] == 3
    codes = [
        row[0]
        for row in connection.execute("SELECT booking_code FROM bookings")
    ]
    assert len(codes) == 1 and len(codes[0]) == 6 and codes[0].isdigit()
    connection.execute(
        """
        INSERT INTO special_resource_access_requests (department_id, user_id)
        VALUES (
            (SELECT department_id FROM users WHERE user_id = ?),
            ?
        )
        """,
        (user_id, user_id),
    )

    assert connection.execute("PRAGMA user_version").fetchone()[0] == 9
    assert connection.execute("SELECT COUNT(*) FROM special_resource_access_requests").fetchone()[0] == 1
    assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1
    assert connection.execute("SELECT COUNT(*) FROM booking_resource").fetchone()[0] == 1
    assert database.migrate(connection) is False
    Database.check_foreign_keys(connection)


def test_bookings_without_resource_view_lists_orphans(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    _booking_id(connection, user_id, resource_id, status_id)
    orphan = connection.execute(
        """
        INSERT INTO bookings (user_id, booking_date, start_time, end_time, booking_status_id)
        VALUES (?, '2026-04-15', '12:00', '13:00', ?)
        """,
        (user_id, status_id),
    ).lastrowid

    assert [
        row[0] for row in connection.execute("SELECT booking_id FROM bookings_without_resource")
    ] == [orphan]


def test_last_resource_cannot_be_reassigned_to_another_booking(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    other_resource = _insert_second_resource(connection)
    first = _booking_id(connection, user_id, resource_id, status_id)
    second = _booking_id(connection, user_id, other_resource, status_id)

    with pytest.raises(sqlite3.IntegrityError, match="booking_requires_resource"):
        connection.execute(
            "UPDATE booking_resource SET booking_id = ? WHERE booking_id = ?",
            (second, first),
        )


def test_user_with_course_bookings_cannot_be_demoted_to_student(connection):
    staff_id, resource_id, course_id, status_id = _course_fixture(connection)
    _insert_course_booking(
        connection, staff_id, resource_id, course_id, status_id, "2026-04-20", "09:00", "10:00"
    )

    with pytest.raises(sqlite3.IntegrityError, match="user_has_course_bookings"):
        connection.execute("UPDATE users SET user_type = 'Student' WHERE user_id = ?", (staff_id,))


def test_staff_without_course_bookings_can_change_type(connection):
    staff_id, _, _, _ = _course_fixture(connection)

    connection.execute(
        "UPDATE users SET user_type = 'Student', user_institutional_id = 'STU000042' WHERE user_id = ?",
        (staff_id,),
    )
    connection.execute(
        "UPDATE users SET user_type = 'Manager', user_institutional_id = 'MGR000042' WHERE user_id = ?",
        (staff_id,),
    )


def test_course_with_bookings_cannot_be_deleted(connection):
    staff_id, resource_id, course_id, status_id = _course_fixture(connection)
    booking_id = _insert_course_booking(
        connection, staff_id, resource_id, course_id, status_id, "2026-04-20", "09:00", "10:00"
    )

    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        connection.execute("DELETE FROM course WHERE course_id = ?", (course_id,))
    assert (
        connection.execute(
            "SELECT course_id FROM bookings WHERE booking_id = ?", (booking_id,)
        ).fetchone()[0]
        == course_id
    )


def test_course_without_bookings_can_be_deleted(connection):
    _, _, course_id, _ = _course_fixture(connection)

    connection.execute("DELETE FROM course WHERE course_id = ?", (course_id,))


@pytest.mark.parametrize(
    ("user_type", "institutional_id"),
    [
        ("Student", "junk"),
        ("Student", "STF000001"),  # prefix of another role
        ("Student", "STU12345"),  # too short
        ("Staff", "STF1234567"),  # too long
        ("Manager", "STU000001"),
    ],
)
def test_institutional_id_must_match_role_format(connection, user_type, institutional_id):
    department_id = (
        _insert_booking_prerequisites(connection)
        and connection.execute("SELECT department_id FROM department").fetchone()[0]
    )

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            INSERT INTO users (
                department_id, user_institutional_id, user_display_name, user_email, user_type
            )
            VALUES (?, ?, 'X', 'x@example.edu', ?)
            """,
            (department_id, institutional_id, user_type),
        )


def test_user_email_is_unique_ignoring_case(connection):
    user_id, _, _ = _insert_booking_prerequisites(connection)

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        connection.execute(
            """
            INSERT INTO users (
                department_id, user_institutional_id, user_display_name, user_email, user_type
            )
            SELECT department_id, 'STU000777', 'Dup', UPPER(user_email), 'Student'
            FROM users WHERE user_id = ?
            """,
            (user_id,),
        )


def test_booking_quantity_cannot_exceed_resource_capacity(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    booking_id = _booking_id(connection, user_id, resource_id, status_id)
    other_resource = _insert_second_resource(connection)
    # resource capacity is 4
    with pytest.raises(sqlite3.IntegrityError, match="quantity_exceeds_capacity"):
        connection.execute(
            "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 5)",
            (booking_id, other_resource),
        )
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 4)",
        (booking_id, other_resource),
    )
    with pytest.raises(sqlite3.IntegrityError, match="quantity_exceeds_capacity"):
        connection.execute(
            "UPDATE booking_resource SET quantity = 5 WHERE booking_id = ? AND resource_id = ?",
            (booking_id, other_resource),
        )


def test_resource_capacity_cannot_exceed_resource_type_maximum(connection):
    _, resource_id, _ = _insert_booking_prerequisites(connection)
    # Study Room maximum is 12
    with pytest.raises(sqlite3.IntegrityError, match="capacity_exceeds_type_maximum"):
        connection.execute(
            "UPDATE resources SET capacity = 13 WHERE resource_id = ?", (resource_id,)
        )
    connection.execute("UPDATE resources SET capacity = 12 WHERE resource_id = ?", (resource_id,))


def test_cancelling_sets_cancelled_at_and_updated_at(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    booking_id = _booking_id(connection, user_id, resource_id, status_id)
    connection.execute(
        "UPDATE bookings SET created_at = '2000-01-01 00:00:00', updated_at = '2000-01-01 00:00:00' WHERE booking_id = ?",
        (booking_id,),
    )
    assert (
        connection.execute(
            "SELECT cancelled_at FROM bookings WHERE booking_id = ?", (booking_id,)
        ).fetchone()[0]
        is None
    )

    connection.execute(
        "UPDATE bookings SET booking_status_id = ? WHERE booking_id = ?",
        (_status_id(connection, "Cancelled"), booking_id),
    )

    cancelled_at, updated_at = connection.execute(
        "SELECT cancelled_at, updated_at FROM bookings WHERE booking_id = ?", (booking_id,)
    ).fetchone()
    assert cancelled_at is not None
    assert updated_at > "2000-01-01 00:00:00"


def test_cancelled_booking_inserted_without_timestamp_gets_one(connection):
    user_id, resource_id, _ = _insert_booking_prerequisites(connection)
    booking_id = _booking_id(connection, user_id, resource_id, _status_id(connection, "Cancelled"))

    assert (
        connection.execute(
            "SELECT cancelled_at FROM bookings WHERE booking_id = ?", (booking_id,)
        ).fetchone()[0]
        is not None
    )


def test_cancelled_at_is_rejected_on_non_cancelled_booking(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    booking_id = _booking_id(connection, user_id, resource_id, status_id)

    with pytest.raises(sqlite3.IntegrityError, match="cancelled_at_requires_cancelled"):
        connection.execute(
            "UPDATE bookings SET cancelled_at = '2026-01-01 00:00:00' WHERE booking_id = ?",
            (booking_id,),
        )
    with pytest.raises(sqlite3.IntegrityError, match="cancelled_at_requires_cancelled"):
        connection.execute(
            """
            INSERT INTO bookings (
                user_id, booking_date, start_time, end_time, booking_status_id, cancelled_at
            )
            VALUES (?, '2026-04-15', '12:00', '13:00', ?, '2026-01-01 00:00:00')
            """,
            (user_id, status_id),
        )


def test_manager_cannot_book_on_behalf_of_a_course(connection):
    staff_id, resource_id, course_id, status_id = _course_fixture(connection)
    department_id = connection.execute("SELECT department_id FROM department").fetchone()[0]
    manager_id = connection.execute(
        """
        INSERT INTO users (
            department_id, user_institutional_id, user_display_name, user_email, user_type
        )
        VALUES (?, 'MGR000001', 'Manager', 'manager@example.edu', 'Manager')
        """,
        (department_id,),
    ).lastrowid

    with pytest.raises(sqlite3.IntegrityError, match="course_booking_requires_staff"):
        _insert_course_booking(
            connection,
            manager_id,
            resource_id,
            course_id,
            status_id,
            "2026-04-20",
            "09:00",
            "10:00",
        )

    booking_id = _insert_course_booking(
        connection, staff_id, resource_id, course_id, status_id, "2026-04-20", "09:00", "10:00"
    )
    with pytest.raises(sqlite3.IntegrityError, match="course_booking_requires_staff"):
        connection.execute(
            "UPDATE bookings SET user_id = ? WHERE booking_id = ?", (manager_id, booking_id)
        )
    with pytest.raises(sqlite3.IntegrityError, match="user_has_course_bookings"):
        connection.execute(
            "UPDATE users SET user_type = 'Manager', user_institutional_id = 'MGR000009' WHERE user_id = ?",
            (staff_id,),
        )


def test_booking_on_a_closure_date_is_rejected(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    other_resource = _insert_second_resource(connection)
    connection.execute(
        "INSERT INTO resource_closure (closure_date, resource_id, reason) VALUES ('2026-04-15', NULL, 'Holiday')"
    )

    for resource in (resource_id, other_resource):
        with pytest.raises(sqlite3.IntegrityError, match="resource_closed"):
            _booking_id(connection, user_id, resource, status_id)
    _booking_id(connection, user_id, resource_id, status_id, date="2026-04-16")


def test_resource_specific_closure_only_closes_that_resource(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    other_resource = _insert_second_resource(connection)
    connection.execute(
        "INSERT INTO resource_closure (closure_date, resource_id, reason) VALUES ('2026-04-15', ?, 'Repair')",
        (resource_id,),
    )

    with pytest.raises(sqlite3.IntegrityError, match="resource_closed"):
        _booking_id(connection, user_id, resource_id, status_id)
    _booking_id(connection, user_id, other_resource, status_id)


def test_rescheduling_onto_a_closure_date_is_rejected(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    booking_id = _booking_id(connection, user_id, resource_id, status_id)
    connection.execute("INSERT INTO resource_closure (closure_date) VALUES ('2026-04-16')")

    with pytest.raises(sqlite3.IntegrityError, match="resource_closed"):
        connection.execute(
            "UPDATE bookings SET booking_date = '2026-04-16' WHERE booking_id = ?", (booking_id,)
        )


def test_duplicate_all_resource_closure_is_rejected(connection):
    connection.execute("INSERT INTO resource_closure (closure_date) VALUES ('2026-12-25')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO resource_closure (closure_date) VALUES ('2026-12-25')")


def test_bookings_needing_attention_flags_future_bookings_on_closed_or_inactive_resources(
    connection,
):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    other_resource = _insert_second_resource(connection)
    closed = _booking_id(connection, user_id, resource_id, status_id, date="2099-01-05")
    inactive = _booking_id(connection, user_id, other_resource, status_id, date="2099-01-05")
    _booking_id(connection, user_id, resource_id, status_id, date="2099-01-06")
    past = _booking_id(connection, user_id, other_resource, status_id, date="2026-04-15")
    connection.execute(
        "INSERT INTO resource_closure (closure_date, resource_id) VALUES ('2099-01-05', ?)",
        (resource_id,),
    )
    connection.execute(
        "UPDATE resources SET is_active = 0 WHERE resource_id = ?", (other_resource,)
    )

    rows = {
        (row[0], row[1])
        for row in connection.execute("SELECT booking_id, reason FROM bookings_needing_attention")
    }

    assert rows == {(closed, "closed_date"), (inactive, "resource_inactive")}
    assert past not in {row[0] for row in rows}


def test_session_slot_cannot_be_deleted_while_bookings_reference_it(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    slot_id = _insert_slot(connection, resource_id)
    _insert_slot_booking(connection, user_id, resource_id, status_id, slot_id)

    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        connection.execute("DELETE FROM session_slot WHERE slot_id = ?", (slot_id,))


def test_rescheduling_a_slot_moves_its_bookings(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    slot_id = _insert_slot(connection, resource_id)
    second_user = _insert_extra_user(connection, 1)
    first = _insert_slot_booking(connection, user_id, resource_id, status_id, slot_id)
    second = _insert_slot_booking(connection, second_user, resource_id, status_id, slot_id)

    connection.execute(
        """
        UPDATE session_slot
        SET session_date = '2026-04-16', start_time = '14:00', end_time = '15:00'
        WHERE slot_id = ?
        """,
        (slot_id,),
    )

    rows = connection.execute(
        "SELECT booking_date, start_time, end_time FROM bookings WHERE booking_id IN (?, ?)",
        (first, second),
    ).fetchall()
    assert rows == [("2026-04-16", "14:00", "15:00")] * 2


def test_rescheduling_a_slot_onto_a_clash_is_rejected_atomically(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    slot_id = _insert_slot(connection, resource_id)
    _insert_slot_booking(connection, user_id, resource_id, status_id, slot_id)
    _booking_id(connection, user_id, resource_id, status_id, start="14:00", end="15:00")

    with pytest.raises(sqlite3.IntegrityError, match="booking_conflict"):
        connection.execute(
            "UPDATE session_slot SET start_time = '14:00', end_time = '15:00' WHERE slot_id = ?",
            (slot_id,),
        )
    assert (
        connection.execute(
            "SELECT start_time FROM session_slot WHERE slot_id = ?", (slot_id,)
        ).fetchone()[0]
        == "09:00"
    )


def test_slot_resource_is_locked_once_it_has_bookings(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    other_resource = _insert_second_resource(connection)
    slot_id = _insert_slot(connection, resource_id)
    empty_slot = _insert_slot(connection, resource_id, start="11:00", end="12:00")
    _insert_slot_booking(connection, user_id, resource_id, status_id, slot_id)

    with pytest.raises(sqlite3.IntegrityError, match="slot_has_bookings"):
        connection.execute(
            "UPDATE session_slot SET resource_id = ? WHERE slot_id = ?", (other_resource, slot_id)
        )
    connection.execute(
        "UPDATE session_slot SET resource_id = ? WHERE slot_id = ?", (other_resource, empty_slot)
    )


def test_slot_capacity_cannot_drop_below_current_attendees(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    slot_id = _insert_slot(connection, resource_id, max_attendees=3)
    for number, user in enumerate((user_id, _insert_extra_user(connection, 1))):
        _insert_slot_booking(connection, user, resource_id, status_id, slot_id)

    with pytest.raises(sqlite3.IntegrityError, match="slot_full"):
        connection.execute(
            "UPDATE session_slot SET max_attendees = 1 WHERE slot_id = ?", (slot_id,)
        )
    connection.execute("UPDATE session_slot SET max_attendees = 2 WHERE slot_id = ?", (slot_id,))


def test_masked_view_fills_weeks_without_bookings_as_suppressed(connection):
    staff_id, resource_id, course_id, status_id = _course_fixture(connection)
    for week_day in ("2026-04-06", "2026-04-20"):  # two weeks apart, gap week between
        for hour in range(9, 14):
            _insert_course_booking(
                connection,
                staff_id,
                resource_id,
                course_id,
                status_id,
                week_day,
                f"{hour:02d}:00",
                f"{hour + 1:02d}:00",
            )

    rows = connection.execute(
        "SELECT week_start, total_bookings FROM seminar_analytics_masked WHERE course_id = ? ORDER BY week_start",
        (course_id,),
    ).fetchall()

    assert rows == [("2026-04-06", 5), ("2026-04-13", "suppressed"), ("2026-04-20", 5)]


def test_booking_export_has_no_identifying_columns(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    _booking_id(connection, user_id, resource_id, status_id)

    cursor = connection.execute("SELECT * FROM booking_export")
    columns = {column[0] for column in cursor.description}
    row = cursor.fetchone()

    assert not columns & {"user_id", "booked_by_name", "booking_reason", "approved_by"}
    assert dict(zip([c[0] for c in cursor.description], row))["resource_names"] == "Room 1"


def _slot_course_fixture(connection, max_attendees=5):
    staff_id, resource_id, course_id, status_id = _course_fixture(connection)
    slot_id = _insert_slot(connection, resource_id, max_attendees=max_attendees)
    return staff_id, resource_id, course_id, status_id, slot_id


def _insert_slot_course_booking(connection, staff_id, resource_id, course_id, status_id, slot_id):
    booking_id = connection.execute(
        """
        INSERT INTO bookings (
            user_id, booking_date, start_time, end_time, booking_status_id, course_id, slot_id
        )
        VALUES (?, '2026-04-15', '09:00', '10:00', ?, ?, ?)
        """,
        (staff_id, status_id, course_id, slot_id),
    ).lastrowid
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 1)",
        (booking_id, resource_id),
    )
    return booking_id


def test_course_booking_takes_the_whole_slot(connection):
    staff_id, resource_id, course_id, status_id, slot_id = _slot_course_fixture(connection)
    student = _insert_extra_user(connection, 1)
    _insert_slot_course_booking(connection, staff_id, resource_id, course_id, status_id, slot_id)

    with pytest.raises(sqlite3.IntegrityError, match="slot_full"):
        _insert_slot_booking(connection, student, resource_id, status_id, slot_id)


def test_course_booking_needs_an_empty_slot(connection):
    staff_id, resource_id, course_id, status_id, slot_id = _slot_course_fixture(connection)
    student = _insert_extra_user(connection, 1)
    _insert_slot_booking(connection, student, resource_id, status_id, slot_id)

    with pytest.raises(sqlite3.IntegrityError, match="slot_full"):
        _insert_slot_course_booking(
            connection, staff_id, resource_id, course_id, status_id, slot_id
        )


def test_cancelled_course_booking_frees_the_slot(connection):
    staff_id, resource_id, course_id, status_id, slot_id = _slot_course_fixture(connection)
    student = _insert_extra_user(connection, 1)
    course_booking = _insert_slot_course_booking(
        connection, staff_id, resource_id, course_id, status_id, slot_id
    )
    connection.execute(
        "UPDATE bookings SET booking_status_id = ? WHERE booking_id = ?",
        (_status_id(connection, "Cancelled"), course_booking),
    )

    _insert_slot_booking(connection, student, resource_id, status_id, slot_id)


def test_marking_a_shared_slot_booking_as_course_is_rejected(connection):
    staff_id, resource_id, course_id, status_id, slot_id = _slot_course_fixture(connection)
    student = _insert_extra_user(connection, 1)
    _insert_slot_booking(connection, student, resource_id, status_id, slot_id)
    staff_booking = _insert_slot_booking(connection, staff_id, resource_id, status_id, slot_id)

    with pytest.raises(sqlite3.IntegrityError, match="slot_full"):
        connection.execute(
            "UPDATE bookings SET course_id = ? WHERE booking_id = ?", (course_id, staff_booking)
        )


def test_staff_can_book_several_students_into_one_slot(connection):
    staff_id, resource_id, _, status_id, slot_id = _slot_course_fixture(connection)
    first, second = _insert_extra_user(connection, 1), _insert_extra_user(connection, 2)

    for student in (first, second):
        booking_id = connection.execute(
            """
            INSERT INTO bookings (
                user_id, booked_for_user_id, booking_date, start_time, end_time,
                booking_status_id, slot_id
            )
            VALUES (?, ?, '2026-04-15', '09:00', '10:00', ?, ?)
            """,
            (staff_id, student, status_id, slot_id),
        ).lastrowid
        connection.execute(
            "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 1)",
            (booking_id, resource_id),
        )

    with pytest.raises(sqlite3.IntegrityError, match="slot_duplicate_attendee"):
        connection.execute(
            """
            INSERT INTO bookings (
                user_id, booked_for_user_id, booking_date, start_time, end_time,
                booking_status_id, slot_id
            )
            VALUES (?, ?, '2026-04-15', '09:00', '10:00', ?, ?)
            """,
            (staff_id, first, status_id, slot_id),
        )


def test_only_staff_can_book_for_someone_else(connection):
    staff_id, resource_id, _, status_id = _course_fixture(connection)
    student, other_student = _insert_extra_user(connection, 1), _insert_extra_user(connection, 2)

    with pytest.raises(sqlite3.IntegrityError, match="booked_for_requires_staff"):
        connection.execute(
            """
            INSERT INTO bookings (
                user_id, booked_for_user_id, booking_date, start_time, end_time, booking_status_id
            )
            VALUES (?, ?, '2026-04-15', '09:00', '10:00', ?)
            """,
            (student, other_student, status_id),
        )
    # booking for yourself explicitly is fine, and staff may book for a student
    for booker, subject, start, end in (
        (student, student, "09:00", "10:00"),
        (staff_id, student, "10:00", "11:00"),
    ):
        booking_id = connection.execute(
            """
            INSERT INTO bookings (
                user_id, booked_for_user_id, booking_date, start_time, end_time, booking_status_id
            )
            VALUES (?, ?, '2026-04-15', ?, ?, ?)
            """,
            (booker, subject, start, end, status_id),
        ).lastrowid
        connection.execute(
            "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 1)",
            (booking_id, resource_id),
        )


def test_staff_with_proxy_bookings_cannot_change_role(connection):
    staff_id, resource_id, _, status_id = _course_fixture(connection)
    student = _insert_extra_user(connection, 1)
    booking_id = connection.execute(
        """
        INSERT INTO bookings (
            user_id, booked_for_user_id, booking_date, start_time, end_time, booking_status_id
        )
        VALUES (?, ?, '2026-04-15', '09:00', '10:00', ?)
        """,
        (staff_id, student, status_id),
    ).lastrowid
    connection.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, ?, 1)",
        (booking_id, resource_id),
    )

    with pytest.raises(sqlite3.IntegrityError, match="user_has_proxy_bookings"):
        connection.execute(
            "UPDATE users SET user_type = 'Manager', user_institutional_id = 'MGR000050' WHERE user_id = ?",
            (staff_id,),
        )


def test_booking_report_shows_who_the_booking_is_for(connection):
    staff_id, resource_id, _, status_id = _course_fixture(connection)
    student = _insert_extra_user(connection, 1)
    connection.execute(
        """
        INSERT INTO bookings (
            user_id, booked_for_user_id, booking_date, start_time, end_time, booking_status_id
        )
        VALUES (?, ?, '2026-04-15', '09:00', '10:00', ?)
        """,
        (staff_id, student, status_id),
    )

    row = connection.execute(
        "SELECT booked_by_name, booked_for_name FROM booking_report"
    ).fetchone()

    assert tuple(row) == ("Staff 42", "Extra 1")


def test_check_foreign_keys_passes_on_a_clean_database(connection):
    Database.check_foreign_keys(connection)


def test_check_foreign_keys_detects_rows_written_without_enforcement(tmp_path: Path):
    path = tmp_path / "orphans.sqlite3"
    enforced = Database(path).connect()
    Database(Path(":memory:")).initialize(enforced)
    enforced.close()

    plain = sqlite3.connect(path)  # foreign keys are off on a plain connection
    plain.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (999, 999, 1)"
    )
    plain.commit()

    with pytest.raises(sqlite3.IntegrityError, match="booking_resource"):
        Database.check_foreign_keys(plain)
    plain.close()


def test_audit_and_booking_timestamps_use_local_time(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    booking_id = _booking_id(connection, user_id, resource_id, status_id)
    connection.execute(
        "UPDATE bookings SET booking_status_id = ? WHERE booking_id = ?",
        (_status_id(connection, "Cancelled"), booking_id),
    )
    expected = connection.execute("SELECT date('now', 'localtime')").fetchone()[0]

    created_at, cancelled_at = connection.execute(
        "SELECT created_at, cancelled_at FROM bookings WHERE booking_id = ?", (booking_id,)
    ).fetchone()

    assert created_at.startswith(expected)
    assert cancelled_at.startswith(expected)


def test_v6_database_migrates_to_current_keeping_users():
    from repositories.database import CURRENT_SCHEMA_VERSION

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    database = Database(Path(":memory:"))
    database.initialize(connection)
    # Recreate the v6 shape: no v7 tables or column.
    connection.executescript(
        """
        DROP TABLE auth_events;
        DROP TABLE auth_challenges;
        DROP TABLE auth_identities;
        ALTER TABLE users DROP COLUMN email_verified_at;
        INSERT INTO department (department_id, department_name) VALUES (1, 'Engineering');
        INSERT INTO users (
            user_id, department_id, user_institutional_id, user_display_name,
            user_email, user_type
        ) VALUES (1, 1, 'STF000001', 'Demo', 'demo@example.invalid', 'Staff');
        PRAGMA user_version = 6;
        """
    )

    assert database.migrate_to_current(connection) == 3
    assert connection.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
    assert tuple(
        connection.execute("SELECT user_institutional_id, email_verified_at FROM users").fetchone()
    ) == ("STF000001", None)
    tables = {
        row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"auth_identities", "auth_challenges", "auth_events"} <= tables
    assert database.migrate_to_current(connection) == 0
    connection.close()


def test_v8_to_v9_adds_retention_support_and_keeps_existing_rows(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    _insert_booking(connection, user_id, resource_id, status_id, "09:00", "10:00")
    connection.commit()

    # Put the database back in its version 8 shape.
    connection.execute("DROP TRIGGER bookings_delete_requires_cancelled")
    connection.execute(
        """
        CREATE TRIGGER bookings_delete_requires_cancelled
        BEFORE DELETE ON bookings
        WHEN (
            SELECT booking_status_text FROM booking_statuses
            WHERE booking_status_id = OLD.booking_status_id
        ) <> 'Cancelled'
        BEGIN
            SELECT RAISE(ABORT, 'delete_requires_cancelled');
        END
        """
    )
    connection.execute("DROP TABLE retention_override")
    connection.execute("DROP TABLE retention_notice")
    connection.execute("ALTER TABLE users DROP COLUMN is_masked")
    connection.execute("PRAGMA user_version = 8")
    connection.commit()

    assert Database(Path(":memory:")).migrate(connection) is True

    assert connection.execute("PRAGMA user_version").fetchone()[0] == 9
    assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1
    assert connection.execute("SELECT is_masked FROM users").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM retention_notice").fetchone()[0] == 0
    with pytest.raises(sqlite3.IntegrityError, match="delete_requires_cancelled"):
        connection.execute("DELETE FROM bookings")
    connection.execute("INSERT INTO retention_override (flag) VALUES (1)")
    connection.execute("DELETE FROM bookings")
    assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 0
    Database.check_foreign_keys(connection)
    assert Database(Path(":memory:")).migrate(connection) is False


def test_a_settled_retention_notice_cannot_keep_its_user(connection):
    user_id, _, _ = _insert_booking_prerequisites(connection)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            INSERT INTO retention_notice (user_id, cutoff_date, notified_on, outcome, processed_on)
            VALUES (?, '2025-01-01', '2026-01-01', 'Deleted', '2026-02-01')
            """,
            (user_id,),
        )


def test_migrations_chain_from_version_7_up_to_the_current_version(connection):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    _insert_booking(connection, user_id, resource_id, status_id, "09:00", "10:00")
    connection.execute("DROP TRIGGER bookings_delete_requires_cancelled")
    connection.execute("DROP TABLE retention_override")
    connection.execute("DROP TABLE retention_notice")
    connection.execute("ALTER TABLE users DROP COLUMN is_masked")
    connection.execute("DROP TABLE auth_events")
    connection.execute("DROP TABLE auth_challenges")
    connection.execute("DROP TABLE auth_identities")
    connection.execute("PRAGMA user_version = 7")
    connection.commit()

    database = Database(Path(":memory:"))
    steps = 0
    while database.migrate(connection):
        steps += 1

    assert steps == 2
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 9
    assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1
    assert connection.execute("SELECT COUNT(*) FROM retention_notice").fetchone()[0] == 0
    assert connection.execute("SELECT is_masked FROM users").fetchone()[0] == 0
    Database.check_foreign_keys(connection)


def test_a_version_9_database_needs_no_migration(connection):
    assert Database(Path(":memory:")).migrate(connection) is False


def _drop_parts(connection, *parts, version):
    statements = {
        "auth": "DROP TABLE auth_events; DROP TABLE auth_challenges; DROP TABLE auth_identities;"
        "ALTER TABLE users DROP COLUMN email_verified_at;",
        "special": "DROP TRIGGER special_resource_access_requires_student;"
        "DROP TRIGGER special_resource_access_requires_student_update;"
        "DROP TABLE special_resource_access;",
        "requests": "DROP TABLE special_resource_access_requests;",
        "retention": "DROP TRIGGER bookings_delete_requires_cancelled;"
        "DROP TABLE retention_override; DROP TABLE retention_notice;"
        "ALTER TABLE users DROP COLUMN is_masked;",
        "codes": "DROP INDEX idx_bookings_booking_code;"
        "ALTER TABLE bookings DROP COLUMN booking_code;",
    }
    connection.executescript(
        "".join(statements[part] for part in parts) + f"PRAGMA user_version = {version};"
    )


@pytest.mark.parametrize(
    ("version", "missing"),
    [
        (7, ("special", "requests", "retention", "codes")),  # sign-in branch
        (7, ("auth", "requests", "retention", "codes")),  # special-access branch
        (8, ("auth", "requests", "retention", "codes")),
        (8, ("requests", "retention", "codes")),
        (9, ("auth",)),  # main before sign-in was merged
        (9, ("auth", "retention")),
        (9, ("codes",)),
    ],
)
def test_every_branch_shape_migrates_to_the_current_schema(connection, version, missing):
    user_id, resource_id, status_id = _insert_booking_prerequisites(connection)
    _insert_booking(connection, user_id, resource_id, status_id, "09:00", "10:00")
    connection.commit()
    _drop_parts(connection, *missing, version=version)
    if "auth" not in missing:
        connection.execute(
            "INSERT INTO auth_events (action, summary) VALUES ('OTP_SENT', 'kept')"
        )
        connection.commit()

    database = Database(Path(":memory:"))
    database.migrate_to_current(connection)

    fresh = sqlite3.connect(":memory:")
    database.initialize(fresh)
    objects = "SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
    assert set(connection.execute(objects)) == set(fresh.execute(objects))
    fresh.close()
    assert {"is_masked", "email_verified_at"} <= Database._columns(connection, "users")
    code = connection.execute("SELECT booking_code FROM bookings").fetchone()[0]
    if "codes" in missing:
        assert len(code) == 6
    if "auth" not in missing:
        assert connection.execute("SELECT summary FROM auth_events").fetchone()[0] == "kept"
    assert database.migrate(connection) is False
    Database.check_foreign_keys(connection)


# ------------------------------------------------------- SQLAlchemy adapter

def _adapter(tmp_path):
    connection = Database(tmp_path / "adapter.db").connect()
    connection.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY, name TEXT UNIQUE)")
    connection.execute(
        "CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER NOT NULL "
        "REFERENCES parent (id))"
    )
    connection.commit()
    return connection


def test_adapter_rows_read_by_name_and_position(tmp_path):
    connection = _adapter(tmp_path)
    try:
        cursor = connection.execute("INSERT INTO parent (name) VALUES (?)", ["a"])
        row = connection.execute(
            "SELECT id, name FROM parent WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    finally:
        connection.close()

    assert row["name"] == row["NAME"] == row[1] == "a"
    assert dict(zip(row.keys(), row)) == {"id": cursor.lastrowid, "name": "a"}


def test_adapter_raises_sqlite_errors_and_enforces_foreign_keys(tmp_path):
    connection = _adapter(tmp_path)
    try:
        connection.execute("INSERT INTO parent (name) VALUES ('a')")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO parent (name) VALUES ('a')")
        connection.rollback()
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO child (parent_id) VALUES (999)")
    finally:
        connection.close()


def test_copy_rows_inserts_parents_first_in_batches(tmp_path):
    source = _adapter(tmp_path)
    target = Database(tmp_path / "target.db").connect()
    try:
        source.executemany("INSERT INTO parent (name) VALUES (?)", [(str(n),) for n in range(7)])
        source.executemany(
            "INSERT INTO child (parent_id) VALUES (?)", [(n % 7 + 1,) for n in range(20)]
        )
        source.commit()
        for statement in (
            "CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER NOT NULL "
            "REFERENCES parent (id))",
            "CREATE TABLE parent (id INTEGER PRIMARY KEY, name TEXT UNIQUE)",
        ):
            target.execute(statement)
        target.commit()

        assert Database.copy_rows(source, target, batch_rows=3) == 27
        assert target.execute("SELECT COUNT(*) FROM child").fetchone()[0] == 20
    finally:
        source.close()
        target.close()
