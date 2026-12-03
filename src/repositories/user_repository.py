"""User, roster, registration, login-attempt and auth-audit queries."""

import sqlite3

from models.user import User, WarwickPerson, WarwickStudent
from repositories.database import Connection

_USER_SELECT = """
SELECT u.user_id, u.user_institutional_id, u.user_display_name, u.user_type,
       d.department_name, c.course_name
FROM users u
JOIN department d ON d.department_id = u.department_id
LEFT JOIN course c ON c.course_id = u.course_id
"""


class UserRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    @staticmethod
    def _to_user(row: sqlite3.Row) -> User:
        return User(
            user_id=row["user_id"],
            institutional_id=row["user_institutional_id"],
            display_name=row["user_display_name"],
            role=row["user_type"],
            department=row["department_name"],
            course=row["course_name"],
        )

    def fetch_user_by_institutional_id(self, institutional_id: str) -> User | None:
        """Fetch a real user by institutional ID. Masked retention placeholders are never found."""
        row = self.connection.execute(
            _USER_SELECT + " WHERE u.user_institutional_id = ? AND u.is_masked = 0",
            (institutional_id,),
        ).fetchone()
        return self._to_user(row) if row else None

    def fetch_user(self, user_id: int) -> User | None:
        """Fetch a user by database identifier."""
        row = self.connection.execute(_USER_SELECT + " WHERE u.user_id = ?", (user_id,)).fetchone()
        return self._to_user(row) if row else None

    def fetch_users(self, role: str | None = None) -> list[User]:
        """Fetch all users, optionally filtered by role."""
        if role is None:
            rows = self.connection.execute(
                _USER_SELECT + " WHERE u.is_masked = 0 ORDER BY u.user_institutional_id"
            )
        else:
            rows = self.connection.execute(
                _USER_SELECT
                + " WHERE u.user_type = ? AND u.is_masked = 0 ORDER BY u.user_institutional_id",
                (role,),
            )
        return [self._to_user(row) for row in rows]

    def insert_warwick_students(self, students: list[WarwickStudent]) -> None:
        """Insert mapped student roster records using parameterised SQL."""
        self.connection.executemany(
            """
            INSERT INTO warwick_students (
                student_id, email, first_name, last_name, department_code, course_code,
                year_of_study, enrolment_status, department_id, course_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    student.student_id,
                    student.email,
                    student.first_name,
                    student.last_name,
                    student.department_code,
                    student.course_code,
                    student.year_of_study,
                    student.enrolment_status,
                    student.department_id,
                    student.course_id,
                )
                for student in students
            ],
        )

    def count_warwick_students(self) -> int:
        return self.connection.execute("SELECT COUNT(*) FROM warwick_students").fetchone()[0]

    def fetch_warwick_student(self, student_id: str) -> WarwickStudent | None:
        row = self.connection.execute(
            """
            SELECT student_id, email, first_name, last_name, department_code, course_code,
                   year_of_study, enrolment_status, department_id, course_id
            FROM warwick_students WHERE student_id = ?
            """,
            (student_id,),
        ).fetchone()
        return WarwickStudent(**dict(row)) if row else None

    def insert_warwick_people(self, people: list[WarwickPerson]) -> None:
        """Insert directory records using parameterised SQL."""
        self.connection.executemany(
            """
            INSERT INTO warwick_people (
                institutional_id, email, first_name, last_name, role, department_code,
                course_code, active, department_id, course_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(institutional_id) DO UPDATE SET
                email = excluded.email,
                first_name = excluded.first_name,
                last_name = excluded.last_name,
                role = excluded.role,
                department_code = excluded.department_code,
                course_code = excluded.course_code,
                active = excluded.active,
                department_id = excluded.department_id,
                course_id = excluded.course_id
            """,
            [
                (
                    person.institutional_id,
                    person.email,
                    person.first_name,
                    person.last_name,
                    person.role,
                    person.department_code,
                    person.course_code,
                    int(person.active),
                    person.department_id,
                    person.course_id,
                )
                for person in people
            ],
        )

    def count_warwick_people(self) -> int:
        return self.connection.execute("SELECT COUNT(*) FROM warwick_people").fetchone()[0]

    def count_warwick_nonstudents(self) -> int:
        return self.connection.execute(
            "SELECT COUNT(*) FROM warwick_people WHERE role IN ('Staff', 'Manager')"
        ).fetchone()[0]

    def fetch_warwick_person(self, institutional_id: str) -> WarwickPerson | None:
        row = self.connection.execute(
            """
            SELECT institutional_id, email, first_name, last_name, role,
                   department_code, course_code, active, department_id, course_id
            FROM warwick_people WHERE institutional_id = ?
            """,
            (institutional_id,),
        ).fetchone()
        if row is None:
            return None
        values = dict(row)
        values["active"] = bool(values["active"])
        return WarwickPerson(**values)

    def registered_person_exists(self, institutional_id: str) -> bool:
        return (
            self.connection.execute(
                "SELECT EXISTS (SELECT 1 FROM users WHERE warwick_person_id = ?)",
                (institutional_id,),
            ).fetchone()[0]
            == 1
        )

    def insert_registered_person(
        self,
        person: WarwickPerson,
        password_hash: str,
    ) -> int:
        student_id = person.institutional_id if person.role == "Student" else None
        cursor = self.connection.execute(
            """
            INSERT INTO users (
                department_id, user_institutional_id, user_display_name, user_email,
                user_type, course_id, password_hash, warwick_person_id, student_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                person.department_id,
                person.institutional_id,
                f"{person.first_name} {person.last_name}",
                person.email.lower(),
                person.role,
                person.course_id,
                password_hash,
                person.institutional_id,
                student_id,
            ),
        )
        return cursor.lastrowid

    def fetch_registered_person(self, institutional_id: str) -> tuple[User, str] | None:
        row = self.connection.execute(
            """
            SELECT u.user_id, u.user_institutional_id, u.user_display_name, u.user_type,
                   u.password_hash, d.department_name, c.course_name
            FROM users u
            JOIN department d ON d.department_id = u.department_id
            LEFT JOIN course c ON c.course_id = u.course_id
            WHERE u.warwick_person_id = ?
            """,
            (institutional_id,),
        ).fetchone()
        if row is None:
            return None
        return self._to_user(row), row["password_hash"]

    def registered_student_exists(self, student_id: str) -> bool:
        return (
            self.connection.execute(
                "SELECT EXISTS (SELECT 1 FROM users WHERE student_id = ?)", (student_id,)
            ).fetchone()[0]
            == 1
        )

    def insert_registered_student(
        self,
        student: WarwickStudent,
        password_hash: str,
    ) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO users (
                department_id, user_institutional_id, user_display_name, user_email,
                user_type, course_id, password_hash, student_id
            )
            VALUES (?, ?, ?, ?, 'Student', ?, ?, ?)
            """,
            (
                student.department_id,
                student.student_id,
                f"{student.first_name} {student.last_name}",
                student.email.lower(),
                student.course_id,
                password_hash,
                student.student_id,
            ),
        )
        return cursor.lastrowid

    def fetch_registered_student(self, student_id: str) -> tuple[User, str] | None:
        row = self.connection.execute(
            """
            SELECT u.user_id, u.user_institutional_id, u.user_display_name, u.user_type,
                   u.password_hash, d.department_name, c.course_name
            FROM users u
            JOIN department d ON d.department_id = u.department_id
            LEFT JOIN course c ON c.course_id = u.course_id
            WHERE u.student_id = ?
            """,
            (student_id,),
        ).fetchone()
        if row is None:
            return None
        return self._to_user(row), row["password_hash"]

    def fetch_login_attempt(self, student_id: str) -> tuple[int, str | None] | None:
        row = self.connection.execute(
            """
            SELECT failed_attempts, locked_until
            FROM auth_login_attempts WHERE institutional_id = ?
            """,
            (student_id,),
        ).fetchone()
        return (row["failed_attempts"], row["locked_until"]) if row else None

    def set_login_attempt(
        self,
        student_id: str,
        failed_attempts: int,
        locked_until: str | None,
    ) -> None:
        self.connection.execute(
            """
            INSERT INTO auth_login_attempts (institutional_id, failed_attempts, locked_until)
            VALUES (?, ?, ?)
            ON CONFLICT(institutional_id) DO UPDATE SET
                failed_attempts = excluded.failed_attempts,
                locked_until = excluded.locked_until
            """,
            (student_id, failed_attempts, locked_until),
        )

    def clear_login_attempt(self, student_id: str) -> None:
        self.connection.execute(
            "DELETE FROM auth_login_attempts WHERE institutional_id = ?", (student_id,)
        )

    def insert_auth_audit(
        self,
        action: str,
        *,
        actor_user_id: int | None,
        student_id: str | None,
        institutional_id: str | None = None,
        summary: str,
    ) -> None:
        self.connection.execute(
            """
            INSERT INTO audit_log (
                actor_user_id, action, change_summary, subject_student_id,
                subject_institutional_id
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                actor_user_id,
                action,
                summary,
                student_id,
                institutional_id if institutional_id is not None else student_id,
            ),
        )

    # ---------------------------------------------------------- sign-in (v7)

    def fetch_session_user(self, user_id: int) -> User | None:
        """A user who may hold a session: directory-linked accounts only.

        Seeded demo accounts (``warwick_person_id IS NULL``) are never returned.
        """
        row = self.connection.execute(
            _USER_SELECT + " WHERE u.user_id = ? AND u.warwick_person_id IS NOT NULL",
            (user_id,),
        ).fetchone()
        return self._to_user(row) if row else None

    def fetch_warwick_person_by_email(self, email: str) -> WarwickPerson | None:
        row = self.connection.execute(
            """
            SELECT institutional_id, email, first_name, last_name, role,
                   department_code, course_code, active, department_id, course_id
            FROM warwick_people WHERE email = ?
            """,
            (email,),
        ).fetchone()
        if row is None:
            return None
        values = dict(row)
        values["active"] = bool(values["active"])
        return WarwickPerson(**values)

    def max_warwick_person_id(self, low: int, high: int) -> int | None:
        """Largest numeric directory ID inside ``[low, high]``."""
        return self.connection.execute(
            """
            SELECT MAX(CAST(institutional_id AS INTEGER)) FROM warwick_people
            WHERE CAST(institutional_id AS INTEGER) BETWEEN ? AND ?
            """,
            (low, high),
        ).fetchone()[0]

    def fetch_registered_user_for_person(self, institutional_id: str) -> User | None:
        row = self.connection.execute(
            _USER_SELECT + " WHERE u.warwick_person_id = ?", (institutional_id,)
        ).fetchone()
        return self._to_user(row) if row else None

    def fetch_user_contact(self, user_id: int) -> tuple[str, str] | None:
        """``(email, display_name)`` for a directory-linked account."""
        row = self.connection.execute(
            """
            SELECT user_email, user_display_name FROM users
            WHERE user_id = ? AND warwick_person_id IS NOT NULL
            """,
            (user_id,),
        ).fetchone()
        return (row["user_email"], row["user_display_name"]) if row else None

    def fetch_user_directory_id(self, user_id: int) -> str | None:
        row = self.connection.execute(
            "SELECT warwick_person_id FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return row[0] if row else None

    def set_email_verified(self, user_id: int, verified_at: str) -> None:
        self.connection.execute(
            """
            UPDATE users SET email_verified_at = COALESCE(email_verified_at, ?)
            WHERE user_id = ?
            """,
            (verified_at, user_id),
        )

    def fetch_email_verified_at(self, user_id: int) -> str | None:
        row = self.connection.execute(
            "SELECT email_verified_at FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return row[0] if row else None

    def email_in_use(self, email: str) -> bool:
        """True when a registry person or any account already uses this email."""
        return (
            self.connection.execute(
                """
                SELECT EXISTS (SELECT 1 FROM warwick_people WHERE email = ?)
                    OR EXISTS (SELECT 1 FROM users WHERE user_email = ?)
                """,
                (email, email),
            ).fetchone()[0]
            == 1
        )

    def fetch_demo_user(self, institutional_id: str) -> User | None:
        """A seeded demo account (no registry link) by its ID, e.g. ``STU000001``."""
        row = self.connection.execute(
            _USER_SELECT
            + " WHERE u.user_institutional_id = ? AND u.warwick_person_id IS NULL"
            " AND u.is_masked = 0",
            (institutional_id,),
        ).fetchone()
        return self._to_user(row) if row else None

    def fetch_demo_users(self) -> list[User]:
        """Fetch only seeded demo accounts, excluding real roster registrations."""
        rows = self.connection.execute(
            _USER_SELECT
            + " WHERE u.warwick_person_id IS NULL AND u.is_masked = 0"
            " ORDER BY u.user_institutional_id"
        )
        return [self._to_user(row) for row in rows]
