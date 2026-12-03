"""SQLite connection, schema creation, migrations and write transactions."""

import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from models.errors import RepositoryIntegrityError

Connection = sqlite3.Connection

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
_V6_TABLES = _V5_TABLES | {"warwick_people"}
_V7_TABLES = _V6_TABLES | {"special_resource_access"}
_V8_TABLES = _V7_TABLES | {"auth_identities", "auth_challenges", "auth_events"}
_V9_TABLES = _V8_TABLES | {"retention_notice", "retention_override", "special_resource_access_requests"}
_CURRENT_TABLES = _V9_TABLES
CURRENT_SCHEMA_VERSION = 9
_V9_COLUMNS = (
    ("users", "is_masked", "INTEGER NOT NULL DEFAULT 0 CHECK (is_masked IN (0, 1))"),
    ("users", "email_verified_at", "TEXT"),
    (
        "bookings",
        "booking_code",
        "TEXT CHECK (booking_code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]')",
    ),
)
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


class Database:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @staticmethod
    def _existing_tables(connection: sqlite3.Connection) -> set[str]:
        return {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }

    @staticmethod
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

    @staticmethod
    def _columns(connection: sqlite3.Connection, table: str) -> set[str]:
        return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}

    def _is_complete(self, connection: sqlite3.Connection, tables: set[str]) -> bool:
        return _CURRENT_TABLES <= tables and all(
            column in self._columns(connection, table) for table, column, _ in _V9_COLUMNS
        )

    def _complete_version_9(self, connection: sqlite3.Connection) -> None:
        """Add whichever v9 parts are missing, in one transaction."""
        migration_path = Path(__file__).with_name("migrations").joinpath("v8_to_v9.sql")
        try:
            # The script begins the transaction and leaves it open.
            connection.executescript(migration_path.read_text(encoding="utf-8"))
            for table, column, definition in _V9_COLUMNS:
                if column not in self._columns(connection, table):
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_bookings_booking_code "
                "ON bookings (booking_code)"
            )
            rows = connection.execute("SELECT booking_id, booking_code FROM bookings").fetchall()
            used_codes = {row[1] for row in rows if row[1]}
            for booking_id in (row[0] for row in rows if not row[1]):
                code = f"{secrets.randbelow(1_000_000):06d}"
                while code in used_codes:
                    code = f"{secrets.randbelow(1_000_000):06d}"
                used_codes.add(code)
                connection.execute(
                    "UPDATE bookings SET booking_code = ? WHERE booking_id = ?",
                    (code, booking_id),
                )
            connection.execute("PRAGMA user_version = 9")
            self.check_foreign_keys(connection)
            connection.commit()
        except BaseException:
            if connection.in_transaction:
                connection.rollback()
            raise

    def migrate(self, connection: sqlite3.Connection) -> bool:
        tables = self._existing_tables(connection)
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version == CURRENT_SCHEMA_VERSION and self._is_complete(connection, tables):
            return False

        if version == 7 and _V6_TABLES <= tables and "special_resource_access" not in tables:
            # The sign-in branch also called its schema "v7", without special access.
            migration_path = Path(__file__).with_name("migrations").joinpath("v6_to_v7.sql")
            connection.executescript(migration_path.read_text(encoding="utf-8"))
            self.check_foreign_keys(connection)
            return True

        if version in (8, 9) and _V7_TABLES <= tables:
            # Also completes v9 databases made before the branches were merged.
            self._complete_version_9(connection)
            return True

        if version == 7 and _V7_TABLES <= tables:
            migration_path = Path(__file__).with_name("migrations").joinpath("v7_to_v8.sql")
            connection.executescript(migration_path.read_text(encoding="utf-8"))
            self.check_foreign_keys(connection)
            return True

        if version == 6 and _V6_TABLES <= tables:
            migration_path = Path(__file__).with_name("migrations").joinpath("v6_to_v7.sql")
            connection.executescript(migration_path.read_text(encoding="utf-8"))
            self.check_foreign_keys(connection)
            return True

        if version == 5 and _V5_TABLES <= tables:
            migration_path = Path(__file__).with_name("migrations").joinpath("v5_to_v6.sql")
            connection.executescript(migration_path.read_text(encoding="utf-8"))
            self.check_foreign_keys(connection)
            return True

        if _V4_TABLES <= tables and version in (3, 4):
            migration_path = Path(__file__).with_name("migrations").joinpath("v4_to_v5.sql")
            connection.executescript(migration_path.read_text(encoding="utf-8"))
            self.check_foreign_keys(connection)
            return True

        if _LEGACY_TABLES <= tables:
            migration_path = Path(__file__).with_name("migrations").joinpath("v1_to_v3.sql")
            connection.executescript(migration_path.read_text(encoding="utf-8"))
            self.check_foreign_keys(connection)
            return True

        if not _CURRENT_TABLES <= tables:
            raise sqlite3.DatabaseError(
                "Database schema is neither current nor recognized legacy schema"
            )
        raise sqlite3.DatabaseError(
            f"Unsupported database schema version {version}; "
            f"expected version {CURRENT_SCHEMA_VERSION}"
        )

    def migrate_to_current(self, connection: sqlite3.Connection) -> int:
        """Apply one migration step at a time until the schema is current."""
        steps = 0
        while self.migrate(connection):
            steps += 1
        return steps

    def initialize(self, connection: sqlite3.Connection) -> None:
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

    @staticmethod
    @contextmanager
    def write_transaction(connection: Connection) -> Iterator[None]:
        """Run repository writes atomically while serializing concurrent writers."""
        if connection.in_transaction:
            connection.commit()
        connection.execute("BEGIN IMMEDIATE")
        try:
            yield
        except sqlite3.IntegrityError as error:
            connection.rollback()
            raise RepositoryIntegrityError(str(error)) from error
        except BaseException:
            connection.rollback()
            raise
        else:
            connection.commit()
