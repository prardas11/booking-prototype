"""Persistence for special-resource access requests."""

from models.resource_access import SpecialResourceAccessRequest
from repositories.database import Connection


class ResourceAccessRequestRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    @staticmethod
    def _request(row) -> SpecialResourceAccessRequest:
        return SpecialResourceAccessRequest(
            request_id=row["request_id"],
            department_id=row["department_id"],
            department_name=row["department_name"],
            requester_user_id=row["requester_user_id"],
            requester_institutional_id=row["requester_institutional_id"],
            requester_name=row["requester_name"],
            requester_department=row["requester_department"],
            status=row["status"],
            requested_at=row["requested_at"],
            reviewer_name=row["reviewer_name"],
            reviewed_at=row["reviewed_at"],
        )

    def _fetch(
        self, where: str = "", parameters: tuple[object, ...] = ()
    ) -> list[SpecialResourceAccessRequest]:
        rows = self.connection.execute(
            f"""
            SELECT request.request_id, request.department_id, resource_department.department_name,
                   request.user_id AS requester_user_id,
                   requester.user_institutional_id AS requester_institutional_id,
                   requester.user_display_name AS requester_name,
                   student_department.department_name AS requester_department,
                   request.status, request.requested_at,
                   reviewer.user_display_name AS reviewer_name, request.reviewed_at
            FROM special_resource_access_requests request
            JOIN department resource_department
              ON resource_department.department_id = request.department_id
            JOIN users requester ON requester.user_id = request.user_id
            JOIN department student_department
              ON student_department.department_id = requester.department_id
            LEFT JOIN users reviewer ON reviewer.user_id = request.reviewed_by
            {where}
            ORDER BY request.requested_at, request.request_id
            """,
            parameters,
        ).fetchall()
        return [self._request(row) for row in rows]

    def find_pending(self, user_id: int, department_id: int) -> bool:
        return self.connection.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM special_resource_access_requests
                WHERE user_id = ? AND department_id = ? AND status = 'Pending'
            )
            """,
            (user_id, department_id),
        ).fetchone()[0] == 1

    def create(self, user_id: int, department_id: int) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO special_resource_access_requests (user_id, department_id)
            VALUES (?, ?)
            """,
            (user_id, department_id),
        )
        return cursor.lastrowid

    def fetch_for_user(self, user_id: int) -> list[SpecialResourceAccessRequest]:
        return self._fetch("WHERE request.user_id = ?", (user_id,))

    def fetch_pending(self) -> list[SpecialResourceAccessRequest]:
        return self._fetch("WHERE request.status = 'Pending'")

    def fetch_pending_by_id(
        self, request_id: int
    ) -> SpecialResourceAccessRequest | None:
        requests = self._fetch(
            "WHERE request.request_id = ? AND request.status = 'Pending'",
            (request_id,),
        )
        return requests[0] if requests else None

    def set_decision(self, request_id: int, reviewer_id: int, status: str) -> None:
        self.connection.execute(
            """
            UPDATE special_resource_access_requests
            SET status = ?, reviewed_by = ?, reviewed_at = datetime('now', 'localtime')
            WHERE request_id = ? AND status = 'Pending'
            """,
            (status, reviewer_id, request_id),
        )

    def fetch_by_id(self, request_id: int) -> SpecialResourceAccessRequest:
        return self._fetch("WHERE request.request_id = ?", (request_id,))[0]
