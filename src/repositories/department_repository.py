"""Department and course queries."""

from repositories.database import Connection


class DepartmentRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def fetch_warwick_reference_ids(
        self,
    ) -> tuple[dict[str, int], dict[tuple[str, str], int]]:
        """Return department and course IDs needed to resolve roster codes."""
        departments = {
            row["department_name"]: row["department_id"]
            for row in self.connection.execute(
                "SELECT department_id, department_name FROM department"
            )
        }
        courses = {
            (row["course_name"], row["department_name"]): row["course_id"]
            for row in self.connection.execute(
                """
                SELECT c.course_id, c.course_name, d.department_name
                FROM course c
                JOIN department d ON d.department_id = c.department_id
                """
            )
        }
        return departments, courses

    def fetch_departments(self) -> list[str]:
        """Fetch department names in display order."""
        return [
            row[0]
            for row in self.connection.execute(
                "SELECT department_name FROM department ORDER BY department_name"
            )
        ]

    def fetch_courses(self) -> list[str]:
        """Fetch course names in display order."""
        return [
            row[0]
            for row in self.connection.execute(
                "SELECT course_name FROM course ORDER BY course_name"
            )
        ]
