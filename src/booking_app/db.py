import sqlite3
from pathlib import Path


_RESOURCE_TYPES = (
    ("Study Room", 12),
    ("Computer Lab", 40),
    ("Specialist Equipment", 6),
    ("Academic Support Session", 30),
    ("Group-work Space", 20),
)
_BOOKING_STATUSES = ("Booked", "Cancelled", "Attended", "No-show")
_V4_TABLES = {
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
_V5_TABLES = _V4_TABLES | {"warwick_students", "auth_login_attempts"}
_CURRENT_TABLES = _V5_TABLES | {"warwick_people"}
_LEGACY_TABLES = {
    "departments",
    "courses",
    "users",
    "resource_types",
    "resources",
    "booking_statuses",
    "bookings",
    "audit_log",
}


def get_connection(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _existing_tables(connection: sqlite3.Connection) -> set[str]:
    return {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }


def check_foreign_keys(connection: sqlite3.Connection) -> None:
    """Raise if any row breaks a foreign key.

    SQLite enforces foreign keys per connection, so a connection that did not
    use get_connection() may have written orphan rows.
    """
    violations = connection.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        tables = ", ".join(sorted({row[0] for row in violations}))
        raise sqlite3.IntegrityError(
            f"{len(violations)} foreign key violation(s) found in: {tables}"
        )


def migrate_database(connection: sqlite3.Connection) -> bool:
    tables = _existing_tables(connection)
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version == 6 and _CURRENT_TABLES <= tables:
        return False

    if version == 5 and _V5_TABLES <= tables:
        migration_path = Path(__file__).with_name("migrations").joinpath("v5_to_v6.sql")
        connection.executescript(migration_path.read_text(encoding="utf-8"))
        check_foreign_keys(connection)
        return True

    if _V4_TABLES <= tables and version in (3, 4):
        migration_path = Path(__file__).with_name("migrations").joinpath("v4_to_v5.sql")
        connection.executescript(migration_path.read_text(encoding="utf-8"))
        check_foreign_keys(connection)
        return True

    if _LEGACY_TABLES <= tables:
        migration_path = Path(__file__).with_name("migrations").joinpath("v1_to_v3.sql")
        connection.executescript(migration_path.read_text(encoding="utf-8"))
        check_foreign_keys(connection)
        return True

    if not _CURRENT_TABLES <= tables:
        raise sqlite3.DatabaseError(
            "Database schema is neither current nor recognized legacy schema"
        )
    raise sqlite3.DatabaseError(
        f"Unsupported database schema version {version}; expected version 6"
    )


def initialize_database(connection: sqlite3.Connection) -> None:
    schema_path = Path(__file__).with_name("schema.sql")
    connection.executescript(schema_path.read_text(encoding="utf-8"))
    connection.executemany(
        """
        INSERT INTO resource_type (resource_type_name, resource_max_capacity)
        VALUES (?, ?)
        """,
        _RESOURCE_TYPES,
    )
    connection.executemany(
        "INSERT INTO booking_statuses (booking_status_text) VALUES (?)",
        ((status,) for status in _BOOKING_STATUSES),
    )
    connection.commit()
