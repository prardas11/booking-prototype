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
        """Open a connection with foreign keys enforced."""
        return Database(self.db_path).connect()

    def ensure_database(self, student_dataset_path: Path) -> None:
        """Prepare the current schema and load the configured Warwick directory once.

        Every call also tops up the upcoming session slots, so there are always
        sessions to book whatever today's date is.
        """
        if not self.db_path.exists():
            Seeder.seed_database(self.db_path)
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
        database = Database(self.db_path)
        connection = database.connect()
        try:
            while database.migrate(connection):
                pass
            users = UserRepository(connection)
            if users.count_warwick_people() == 0 or users.count_warwick_nonstudents() == 0:
                Seeder.load_warwick_people(connection, dataset_path)
            Seeder.add_upcoming_session_slots(connection)
            Seeder.add_disruption_demo(connection)
        finally:
            connection.close()
