"""Retention notices and run summaries (BR-40 to BR-44)."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

RetentionChoice = Literal["Agree", "Opt out"]
RETENTION_CHOICES: tuple[RetentionChoice, ...] = ("Agree", "Opt out")


@dataclass(frozen=True)
class RetentionNotice:
    notice_id: int
    user_id: int | None
    cutoff_date: date
    notified_on: date
    response: RetentionChoice | None
    responded_on: date | None
    outcome: Literal["Deleted", "Masked"] | None
    processed_on: date | None
    bookings_affected: int | None
    booking_count: int = 0
    reply_by: date | None = None

    @property
    def is_open(self) -> bool:
        return self.outcome is None


@dataclass(frozen=True)
class RetentionRunSummary:
    notices_issued: int
    notices_deleted: int
    notices_masked: int
    bookings_deleted: int
    bookings_masked: int
    audit_rows_purged: int = 0
