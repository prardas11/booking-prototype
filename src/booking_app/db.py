import sqlite3
from pathlib import Path


_RESOURCE_TYPES = (
    "Study Room",
    "Computer Lab",
    "Specialist Equipment",
    "Academic Support Session",
    "Group-work Space",
)
_BOOKING_STATUSES = ("Booked", "Cancelled", "Attended", "No-show")


def get_connection(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(connection: sqlite3.Connection) -> None:
    schema_path = Path(__file__).with_name("schema.sql")
    connection.executescript(schema_path.read_text(encoding="utf-8"))
    connection.executemany(
        "INSERT INTO resource_types (name) VALUES (?)",
        ((resource_type,) for resource_type in _RESOURCE_TYPES),
    )
    connection.executemany(
        "INSERT INTO booking_statuses (name) VALUES (?)",
        ((status,) for status in _BOOKING_STATUSES),
    )
    connection.commit()
