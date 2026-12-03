"""Retention review: notify, record replies, then delete or mask due bookings (BR-40 to BR-44).

A booking is due 12 months after its date and belongs to the person it is for. The
simulated notice is a ``retention_notice`` row. A reply of ``Agree`` or no reply within 30
days deletes the booking; ``Opt out`` keeps it with every personal link masked.

Run it with ``python -m features.retention.retention_service``. It is deliberately not run
at app start-up, because it deletes data.
"""

import argparse
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import config
from features.auth.permission_policy import PermissionPolicy
from models.errors import PermissionDenied, ValidationError
from models.retention import (
    RETENTION_CHOICES,
    RetentionNotice,
    RetentionRunSummary,
    RetentionStatus,
)
from models.user import User
from repositories.database import Connection, Database
from repositories.retention_repository import RetentionRepository

_MASKED_REASON = "Masked"


class RetentionService:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.repository = RetentionRepository(connection)

    @staticmethod
    def cutoff_date(today: date) -> date:
        """Bookings dated on or before this are due for review."""
        years, months = divmod(config.RETENTION_MONTHS, 12)
        year, month = today.year - years, today.month - months
        if month < 1:
            year, month = year - 1, month + 12
        for day in (today.day, 28):
            try:
                return date(year, month, day)
            except ValueError:
                continue
        raise AssertionError("unreachable")

    @staticmethod
    def reply_by(notice: RetentionNotice) -> date:
        return notice.notified_on + timedelta(days=config.RETENTION_REPLY_DAYS)

    def _with_deadline(self, notice: RetentionNotice) -> RetentionNotice:
        return replace(notice, reply_by=self.reply_by(notice))

    # -------------------------------------------------------------- status

    def status(self, user: User, today: date | None = None) -> RetentionStatus:
        """Read-only counts for the Learning Resources Manager (BR-45)."""
        PermissionPolicy.require(
            PermissionPolicy.can_view_retention(user),
            "The retention status is available to the Learning Resources Manager only.",
        )
        today = today or date.today()
        cutoff = self.cutoff_date(today)
        counts = self.repository.fetch_status_counts()
        oldest = counts["oldest_awaiting"]
        deadline = (
            date.fromisoformat(oldest) + timedelta(days=config.RETENTION_REPLY_DAYS)
            if oldest
            else None
        )
        expired = sum(
            1
            for notice in self.repository.fetch_open_notices()
            if self.is_due(notice, today)
        )
        last = counts["last_processed"]
        return RetentionStatus(
            cutoff_date=cutoff,
            due_people_without_notice=len(self.repository.fetch_users_with_due_bookings(cutoff)),
            awaiting_reply=counts["awaiting"],
            replied_agree=counts["agree"],
            replied_opt_out=counts["opt_out"],
            ready_to_process=expired,
            next_reply_deadline=deadline,
            notices_deleted=counts["deleted_notices"],
            notices_masked=counts["masked_notices"],
            bookings_deleted=counts["deleted"],
            bookings_masked=counts["masked"],
            masked_accounts=counts["masked_accounts"],
            last_processed_on=date.fromisoformat(last) if last else None,
        )

    # ------------------------------------------------------------- notices

    def pending_notice(self, user: User) -> RetentionNotice | None:
        """The user's open notice, if any."""
        notice = self.repository.fetch_open_notice(user.user_id)
        return self._with_deadline(notice) if notice else None

    def issue_notices(self, today: date) -> int:
        """Notify every person with a due booking and no open notice. Returns the count."""
        cutoff = self.cutoff_date(today)
        with Database.write_transaction(self.connection):
            people = self.repository.fetch_users_with_due_bookings(cutoff)
            for user_id in people:
                self.repository.insert_notice(user_id, cutoff, today)
        return len(people)

    def respond(
        self, user: User, notice_id: int, choice: str, *, today: date | None = None
    ) -> RetentionNotice:
        """Record the user's reply. They may change it until the notice is processed."""
        if choice not in RETENTION_CHOICES:
            raise ValidationError(["Choose Agree or Opt out."])
        notice = self.repository.fetch_notice(notice_id)
        if notice is None or notice.user_id != user.user_id:
            raise PermissionDenied("You can only reply to your own retention notice.")
        if not notice.is_open:
            raise ValidationError(["This notice has already been settled."])
        with Database.write_transaction(self.connection):
            self.repository.record_response(notice_id, choice, today or date.today())
        return self._with_deadline(self.repository.fetch_notice(notice_id))

    # ---------------------------------------------------------- processing

    def is_due(self, notice: RetentionNotice, today: date) -> bool:
        return notice.response is not None or today >= self.reply_by(notice)

    def process_due_notices(self, today: date) -> tuple[int, int, int, int]:
        """Apply every replied or expired notice.

        Returns (notices deleted, notices masked, bookings deleted, bookings masked).
        """
        deleted_notices = masked_notices = deleted_bookings = masked_bookings = 0
        for notice in self.repository.fetch_open_notices():
            if not self.is_due(notice, today):
                continue
            mask = notice.response == "Opt out"
            with Database.write_transaction(self.connection):
                ids = self.repository.fetch_due_booking_ids(notice.user_id, notice.cutoff_date)
                self.repository.set_override(True)
                try:
                    for booking_id in ids:
                        if mask:
                            self._mask_booking(booking_id)
                        else:
                            self.repository.delete_booking_and_audit(booking_id)
                finally:
                    self.repository.set_override(False)
                self.repository.close_notice(
                    notice.notice_id, "Masked" if mask else "Deleted", today, len(ids)
                )
            if mask:
                masked_notices += 1
                masked_bookings += len(ids)
            else:
                deleted_notices += 1
                deleted_bookings += len(ids)
        return deleted_notices, masked_notices, deleted_bookings, masked_bookings

    def _mask_booking(self, booking_id: int) -> None:
        """Replace everyone linked to the booking with fresh, unlinked placeholders."""
        placeholders: dict[int, int] = {}

        def masked(original_id: int) -> int:
            if original_id not in placeholders:
                placeholders[original_id] = self.repository.insert_masked_user(original_id)
            return placeholders[original_id]

        booker, booked_for = self.repository.fetch_booking_people(booking_id)
        new_booker = masked(booker)
        new_booked_for = None if booked_for is None else masked(booked_for)
        for actor_id in self.repository.fetch_audit_actor_ids(booking_id):
            self.repository.relink_audit_actor(booking_id, actor_id, masked(actor_id))
        self.repository.relink_booking(booking_id, new_booker, new_booked_for, _MASKED_REASON)

    def purge_old_audit_rows(self, today: date) -> int:
        """Delete audit rows with no booking that are 12 months old (BR-44)."""
        with Database.write_transaction(self.connection):
            return self.repository.purge_audit_rows_without_booking(self.cutoff_date(today))

    def run(self, today: date | None = None) -> RetentionRunSummary:
        """One scheduled pass: apply what is due, purge old audit rows, notify anyone due."""
        today = today or date.today()
        deleted_n, masked_n, deleted_b, masked_b = self.process_due_notices(today)
        purged = self.purge_old_audit_rows(today)
        issued = self.issue_notices(today)
        return RetentionRunSummary(issued, deleted_n, masked_n, deleted_b, masked_b, purged)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one retention pass (BR-40 to BR-44).")
    parser.add_argument("--db", type=Path, default=config.DB_PATH)
    parser.add_argument("--today", type=date.fromisoformat, default=None, help="YYYY-MM-DD")
    args = parser.parse_args()
    database = Database(args.db)
    connection = database.connect()
    try:
        while database.migrate(connection):
            pass
        summary = RetentionService(connection).run(args.today)
    finally:
        connection.close()
    print(
        f"Notices issued: {summary.notices_issued}. "
        f"Deleted {summary.bookings_deleted} booking(s) ({summary.notices_deleted} notice(s)); "
        f"masked {summary.bookings_masked} booking(s) ({summary.notices_masked} notice(s)). "
        f"Audit rows purged: {summary.audit_rows_purged}."
    )


if __name__ == "__main__":
    main()
