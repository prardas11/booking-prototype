"""Database preparation: schema, migrations, demo data and the Warwick directory."""

from pathlib import Path

import config
from repositories.database import Connection, Database
from repositories.seeder import Seeder
from repositories.user_repository import UserRepository


class SetupService:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    def connect(self) -> Connection:
        """Open a connection to a local SQLite file with foreign keys enforced."""
        return Database(self.db_path).connect()

    @staticmethod
    def wrap_session(session) -> Connection:
        """Use a SQLAlchemy session (from ``st.connection``) as the app's connection."""
        return Database.wrap_session(session)

    @staticmethod
    def _dataset(student_dataset_path: Path) -> Path:
        """The directory CSV; the default synthetic fixture is generated when missing."""
        dataset_path = Path(student_dataset_path)
        if not dataset_path.exists():
            if (
                dataset_path.resolve()
                != config.PROJECT_ROOT.joinpath("data", "warwick_people.csv").resolve()
            ):
                raise FileNotFoundError(
                    f"Configured Warwick directory dataset not found: {dataset_path}"
                )
            Seeder.generate_warwick_people_csv(dataset_path)
        return dataset_path

    @staticmethod
    def _top_up(connection: Connection, dataset_path: Path) -> None:
        users = UserRepository(connection)
        if users.count_warwick_people() == 0 or users.count_warwick_nonstudents() == 0:
            Seeder.load_warwick_people(connection, dataset_path)
        Seeder.add_upcoming_session_slots(connection)

    def ensure_database(self, student_dataset_path: Path) -> None:
        """Prepare a local SQLite file: schema, migrations, demo data, directory.

        Every call also tops up the upcoming session slots, so there are always
        sessions to book whatever today's date is.
        """
        if not self.db_path.exists():
            Seeder.seed_database(self.db_path)
        dataset_path = self._dataset(student_dataset_path)
        database = Database(self.db_path)
        connection = database.connect()
        try:
            database.migrate_to_current(connection)
            self._top_up(connection, dataset_path)
        finally:
            connection.close()

    @classmethod
    def init_db(cls, connection: Connection, student_dataset_path: Path) -> None:
        """Idempotent start-up for the app's database (behind ``st.connection``).

        Creates missing tables, triggers and lookup rows; seeds the demo data when the
        database has none (fresh or purged); then loads the directory and tops up the
        upcoming session slots.
        """
        dataset_path = cls._dataset(student_dataset_path)
        Database().init_db(connection)
        has_resources = connection.execute(
            "SELECT EXISTS (SELECT 1 FROM resources)"
        ).fetchone()[0]
        if not has_resources:
            Seeder.seed_into(connection, dataset_path)
        cls._top_up(connection, dataset_path)

    @staticmethod
    def purge(connection: Connection) -> int:
        """Delete every row from every app table; returns the number of rows deleted."""
        return Database().purge(connection)
