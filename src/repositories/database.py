"""Database connections, schema creation, migrations and write transactions.

Every connection goes through SQLAlchemy over a SQLite file: the app's
``st.connection`` session, or a file opened directly by tests and command-line tools.
Repositories keep the small ``sqlite3``-style surface (``execute``, ``lastrowid``,
``row["name"]``) through ``SessionConnection``.
"""

import functools
import secrets
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from models.errors import RepositoryIntegrityError

_FOREIGN_KEYS_FLAG = "_booking_foreign_keys_on"
_FILE_ENGINES: dict[str, Engine] = {}


def _enable_foreign_keys(dbapi_connection, _record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.close()


@functools.lru_cache(maxsize=512)
def _row_type(keys: tuple[str, ...]) -> type:
    """A tuple that can also be read by column name, like ``sqlite3.Row``."""
    index: dict[str, int] = {}
    for position, key in enumerate(keys):
        index.setdefault(key.lower(), position)

    class Row(tuple):
        __slots__ = ()

        def __getitem__(self, key):
            if isinstance(key, str):
                try:
                    return tuple.__getitem__(self, index[key.lower()])
                except KeyError:
                    raise IndexError(f"No item with that key: {key}") from None
            return tuple.__getitem__(self, key)

        def keys(self) -> list[str]:
            return list(keys)

    return Row


def _as_sqlite_error(error: DBAPIError) -> BaseException:
    """Unwrap SQLAlchemy's wrapper so repositories see the original sqlite3 error."""
    return error.orig if isinstance(error.orig, sqlite3.Error) else error


class _Cursor:
    def __init__(self, result=None) -> None:
        self._result = result
        self.lastrowid = getattr(result, "lastrowid", None)
        self.rowcount = getattr(result, "rowcount", -1)
        returns_rows = result is not None and result.returns_rows
        self._row = _row_type(tuple(result.keys())) if returns_rows else None
        self.description = (
            tuple((key, None, None, None, None, None, None) for key in result.keys())
            if returns_rows
            else None
        )

    def fetchone(self):
        if self._row is None:
            return None
        row = self._result.fetchone()
        return None if row is None else self._row(row)

    def fetchmany(self, size: int = 1) -> list:
        if self._row is None:
            return []
        return [self._row(row) for row in self._result.fetchmany(size)]

    def fetchall(self) -> list:
        if self._row is None:
            return []
        return [self._row(row) for row in self._result.fetchall()]

    def __iter__(self) -> Iterator:
        return iter(self.fetchall())

    def close(self) -> None:
        if self._result is not None:
            self._result.close()


class SessionConnection:
    """A ``sqlite3.Connection``-shaped wrapper around one SQLAlchemy ``Session``.

    Statements run on the session's connection, so writes become visible to every
    other user as soon as ``commit()`` (``Session.commit()``) returns. Errors are
    re-raised as the original ``sqlite3`` exceptions.
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        engine = session.get_bind()
        if not getattr(engine, _FOREIGN_KEYS_FLAG, False):
            event.listen(engine, "connect", _enable_foreign_keys)
            setattr(engine, _FOREIGN_KEYS_FLAG, True)
            # Pooled connections opened before the listener need it too.
            self.execute("PRAGMA foreign_keys = ON")

    @property
    def session(self) -> Session:
        return self._session

    def _driver_connection(self):
        return self._session.connection().connection.driver_connection

    @staticmethod
    def _one_parameter_set(parameters: Any) -> Any:
        # SQLAlchemy reads a list as many parameter sets; sqlite3 reads it as one.
        return tuple(parameters) if isinstance(parameters, list) else parameters

    def execute(self, sql: str, parameters: Any = ()) -> _Cursor:
        try:
            result = self._session.connection().exec_driver_sql(
                sql, self._one_parameter_set(parameters)
            )
        except DBAPIError as error:
            raise _as_sqlite_error(error) from error
        return _Cursor(result)

    def executemany(self, sql: str, parameter_sets: Iterable[Any]) -> _Cursor:
        rows = [self._one_parameter_set(parameters) for parameters in parameter_sets]
        if not rows:
            return _Cursor()
        try:
            result = self._session.connection().exec_driver_sql(sql, rows)
        except DBAPIError as error:
            raise _as_sqlite_error(error) from error
        return _Cursor(result)

    def executescript(self, script: str) -> None:
        self._driver_connection().executescript(script)

    @property
    def in_transaction(self) -> bool:
        return self._driver_connection().in_transaction

    def commit(self) -> None:
        self._session.commit()

    def rollback(self) -> None:
        self._session.rollback()

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> "SessionConnection":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()


Connection = SessionConnection | sqlite3.Connection


def split_sql_script(script: str) -> list[str]:
    """Split a script into complete statements (trigger bodies stay whole)."""
    statements: list[str] = []
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            statement = pending.strip()
            if statement and statement != ";":
                statements.append(statement)
            pending = ""
    if pending.strip():
        statements.append(pending.strip())
    return statements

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
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path

    @staticmethod
    def wrap_session(session: Session) -> SessionConnection:
        """Use a SQLAlchemy session (e.g. from ``st.connection``) as a repository connection."""
        return SessionConnection(session)

    @staticmethod
    def file_engine(db_path: Path) -> Engine:
        """One engine per local SQLite file (tests and command-line tools).

        NullPool opens a fresh file handle per checkout, so a file that is deleted
        and re-created (``--reset``) is never served from a stale pooled handle.
        """
        key = str(Path(db_path).resolve())
        engine = _FILE_ENGINES.get(key)
        if engine is None:
            engine = create_engine(f"sqlite:///{key}", poolclass=NullPool)
            _FILE_ENGINES[key] = engine
        return engine

    def connect(self) -> SessionConnection:
        if self.db_path is None:
            raise ValueError("Database.connect() needs a db_path; use wrap_session() otherwise")
        return SessionConnection(Session(self.file_engine(self.db_path)))

    @staticmethod
    def _existing_tables(connection: Connection) -> set[str]:
        return {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }

    @staticmethod
    def app_tables(connection: Connection) -> list[str]:
        """App tables, parents before children (safe order for inserts)."""
        names = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid"
            )
        ]
        parents = {
            name: {
                row[2]
                for row in connection.execute(f'PRAGMA foreign_key_list("{name}")')
                if row[2] != name and row[2] in names
            }
            for name in names
        }
        ordered: list[str] = []
        while len(ordered) < len(names):
            ready = [
                name
                for name in names
                if name not in ordered and parents[name] <= set(ordered)
            ]
            if not ready:  # a cycle: keep creation order for the rest
                ready = [name for name in names if name not in ordered]
            ordered.extend(ready)
        return ordered

    def init_db(self, connection: Connection) -> bool:
        """Create any missing tables, indexes, triggers, views and lookup rows.

        Idempotent (``CREATE ... IF NOT EXISTS`` / ``INSERT OR IGNORE``), so it is safe
        on every start-up and rebuilds a fresh or purged database. Older schemas are
        migrated first. Returns True when the schema was created from nothing.
        """
        tables = self._existing_tables(connection) - {"sqlite_sequence"}
        if tables:
            self.migrate_to_current(connection)
        schema_path = Path(__file__).with_name("schema.sql")
        try:
            for statement in split_sql_script(schema_path.read_text(encoding="utf-8")):
                if statement.upper().startswith("PRAGMA"):
                    continue
                connection.execute(statement)
            connection.executemany(
                "INSERT OR IGNORE INTO resource_type "
                "(resource_type_name, resource_max_capacity) VALUES (?, ?)",
                _RESOURCE_TYPES,
            )
            connection.executemany(
                "INSERT OR IGNORE INTO booking_statuses (booking_status_text) VALUES (?)",
                [(status,) for status in _BOOKING_STATUSES],
            )
            if not tables:
                connection.execute(f"PRAGMA user_version = {CURRENT_SCHEMA_VERSION}")
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        return not tables

    def purge(self, connection: Connection) -> int:
        """Delete every row from every app table and return how many rows went.

        Triggers (e.g. "only cancelled bookings may be deleted") are dropped for the
        delete and re-created from schema.sql in the same transaction.
        """
        tables = self.app_tables(connection)
        triggers = [
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")
        ]
        schema_path = Path(__file__).with_name("schema.sql")
        deleted = 0
        try:
            for trigger in triggers:
                connection.execute(f'DROP TRIGGER IF EXISTS "{trigger}"')
            for table in reversed(tables):  # children first
                deleted += max(connection.execute(f'DELETE FROM "{table}"').rowcount, 0)
            if "sqlite_sequence" in self._existing_tables(connection):
                connection.execute("DELETE FROM sqlite_sequence")
            for statement in split_sql_script(schema_path.read_text(encoding="utf-8")):
                if statement.upper().startswith("CREATE TRIGGER"):
                    connection.execute(statement)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        return deleted

    @classmethod
    def copy_rows(cls, source: Connection, target: Connection, batch_rows: int = 500) -> int:
        """Copy every row from source into target in one transaction.

        Rows already in target (same key) are kept.
        """
        copied = 0
        try:
            copied = cls._copy_tables(source, target, batch_rows)
            cls.check_foreign_keys(target)
            target.commit()
        except BaseException:
            target.rollback()
            raise
        return copied

    @classmethod
    def _copy_tables(cls, source: Connection, target: Connection, batch_rows: int) -> int:
        copied = 0
        for table in cls.app_tables(source):
            columns = [row[1] for row in source.execute(f'PRAGMA table_info("{table}")')]
            rows = source.execute(
                f'SELECT {", ".join(chr(34) + c + chr(34) for c in columns)} '
                f'FROM "{table}" ORDER BY rowid'
            ).fetchall()
            if not rows:
                continue
            per_statement = max(1, min(batch_rows, 30_000 // len(columns)))
            placeholder = "(" + ", ".join("?" * len(columns)) + ")"
            column_list = ", ".join(f'"{column}"' for column in columns)
            for start in range(0, len(rows), per_statement):
                chunk = rows[start : start + per_statement]
                target.execute(
                    f'INSERT OR IGNORE INTO "{table}" ({column_list}) VALUES '
                    + ", ".join([placeholder] * len(chunk)),
                    tuple(value for row in chunk for value in row),
                )
                copied += len(chunk)
        return copied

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
