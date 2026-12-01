"""Inclusive date period."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class DateRange:
    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError("The period's end date must be on or after its start date.")

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1
