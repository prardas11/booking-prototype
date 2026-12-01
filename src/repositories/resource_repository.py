"""Resource and closure queries."""

from models.date_range import DateRange
from models.resource import Resource
from repositories.database import Connection



class ResourceRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def fetch_resources(
        self, *, active_only: bool = False
    ) -> list[Resource]:
        """Fetch resources, optionally excluding inactive resources."""
        sql = """
            SELECT r.resource_id, r.name, rt.resource_type_name, d.department_name,
                   r.capacity, r.open_time, r.close_time, r.weekday_open,
                   r.weekend_open, r.is_active
            FROM resources r
            JOIN resource_type rt ON rt.resource_type_id = r.resource_type_id
            JOIN department d ON d.department_id = r.department_id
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

    def fetch_closures(
        self, period: DateRange
    ) -> list[tuple[str, int | None]]:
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
