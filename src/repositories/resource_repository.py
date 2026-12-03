"""Resource and closure queries."""

from models.date_range import DateRange
from models.resource_access import SpecialResourceAccessOption
from models.resource import Resource
from repositories.database import Connection


class ResourceRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def fetch_resources(self, *, active_only: bool = False) -> list[Resource]:
        """Fetch resources, optionally excluding inactive resources."""
        sql = """
            SELECT r.resource_id, r.name, rt.resource_type_name, d.department_name,
                   r.capacity, r.open_time, r.close_time, r.weekday_open,
                   r.weekend_open, r.is_active
            FROM resources r
            JOIN resource_type rt ON rt.resource_type_id = r.resource_type_id
            LEFT JOIN department d ON d.department_id = r.department_id
        """
        if active_only:
            sql += " WHERE r.is_active = 1"
        sql += " ORDER BY rt.resource_type_name, r.name"
        return [
            Resource(
                resource_id=row["resource_id"],
                name=row["name"],
                resource_type=row["resource_type_name"],
                department=row["department_name"],
                capacity=row["capacity"],
                open_time=row["open_time"],
                close_time=row["close_time"],
                weekday_open=bool(row["weekday_open"]),
                weekend_open=bool(row["weekend_open"]),
                is_active=bool(row["is_active"]),
            )
            for row in self.connection.execute(sql)
        ]

    def fetch_closures(self, period: DateRange) -> list[tuple[str, int | None]]:
        """(closure_date, resource_id or None for all resources) within the period."""
        return [
            (row["closure_date"], row["resource_id"])
            for row in self.connection.execute(
                """
                SELECT closure_date, resource_id FROM resource_closure
                WHERE closure_date BETWEEN ? AND ?
                """,
                (period.start.isoformat(), period.end.isoformat()),
            )
        ]

    def insert_special_resource_access(self, department_id: int, user_id: int) -> None:
        """Grant a user's access to special resources in a department."""
        self.connection.execute(
            """
            INSERT INTO special_resource_access (department_id, user_id)
            VALUES (?, ?)
            """,
            (department_id, user_id),
        )

    def delete_special_resource_access(self, department_id: int, user_id: int) -> None:
        """Revoke a user's access to special resources in a department."""
        self.connection.execute(
            """
            DELETE FROM special_resource_access
            WHERE department_id = ? AND user_id = ?
            """,
            (department_id, user_id),
        )

    def is_special_resource(self, resource_id: int) -> bool:
        """Return whether the resource's department has special-access entries."""
        return bool(
            self.connection.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM resources resource
                    JOIN special_resource_access access
                      ON access.department_id = resource.department_id
                    WHERE resource.resource_id = ?
                )
                """,
                (resource_id,),
            ).fetchone()[0]
        )

    def student_has_access(self, user_id: int, resource_id: int) -> bool:
        """Return whether this user's internal ID is listed for the resource department."""
        return bool(
            self.connection.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM resources resource
                    JOIN special_resource_access access
                      ON access.department_id = resource.department_id
                    WHERE resource.resource_id = ?
                      AND access.user_id = ?
                )
                """,
                (resource_id, user_id),
            ).fetchone()[0]
        )

    def special_resource_department_names(self) -> set[str]:
        return {
            row["department_name"]
            for row in self.connection.execute(
                """
                SELECT DISTINCT department.department_name
                FROM special_resource_access access
                JOIN department ON department.department_id = access.department_id
                """
            )
        }

    def student_special_access_department_names(self, user_id: int) -> set[str]:
        return {
            row["department_name"]
            for row in self.connection.execute(
                """
                SELECT department.department_name
                FROM special_resource_access access
                JOIN department ON department.department_id = access.department_id
                WHERE access.user_id = ?
                """,
                (user_id,),
            )
        }

    def special_resource_access_options(
        self, *, active_only: bool = True
    ) -> list[SpecialResourceAccessOption]:
        active_filter = "AND resource.is_active = 1" if active_only else ""
        rows = self.connection.execute(
            f"""
            SELECT DISTINCT department.department_id, department.department_name, resource.name,
                   resource.resource_id
            FROM special_resource_access access
            JOIN department ON department.department_id = access.department_id
            JOIN resources resource ON resource.department_id = department.department_id
            WHERE 1 = 1 {active_filter}
            ORDER BY department.department_name, resource.resource_id
            """
        ).fetchall()
        options: dict[int, tuple[str, list[str]]] = {}
        for row in rows:
            department_id = row["department_id"]
            if department_id not in options:
                options[department_id] = (row["department_name"], [])
            options[department_id][1].append(row["name"])
        return [
            SpecialResourceAccessOption(department_id, name, tuple(resource_names))
            for department_id, (name, resource_names) in options.items()
        ]

    def department_has_special_resources(self, department_id: int) -> bool:
        return bool(
            self.connection.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM special_resource_access WHERE department_id = ?
                )
                """,
                (department_id,),
            ).fetchone()[0]
        )

    def student_has_department_access(self, user_id: int, department_id: int) -> bool:
        return bool(
            self.connection.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM special_resource_access
                    WHERE department_id = ? AND user_id = ?
                )
                """,
                (department_id, user_id),
            ).fetchone()[0]
        )

    def grant_special_resource_access(self, department_id: int, user_id: int) -> None:
        self.connection.execute(
            """
            INSERT OR IGNORE INTO special_resource_access (department_id, user_id)
            VALUES (?, ?)
            """,
            (department_id, user_id),
        )
