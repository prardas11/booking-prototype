"""Normalised bookings table built from analytics rows (no user identifiers)."""

import pandas as pd

from models.booking import ACTIVE_STATUSES

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
NO_COURSE_LABEL = "Not linked to a course"

_COLUMNS = [
    "booking_date",
    "start_time",
    "end_time",
    "status",
    "resource_id",
    "resource_name",
    "resource_type",
    "department",
    "attendee_role",
    "course",
]


class BookingFrame:
    @staticmethod
    def bookings_frame(rows: list[dict]) -> pd.DataFrame:
        frame = pd.DataFrame(rows, columns=_COLUMNS)
        frame["booking_date"] = pd.to_datetime(frame["booking_date"])
        frame["start_minute"] = (
            BookingFrame._minutes(frame["start_time"]) if len(frame) else pd.Series(dtype=int)
        )
        frame["end_minute"] = (
            BookingFrame._minutes(frame["end_time"]) if len(frame) else pd.Series(dtype=int)
        )
        frame["minutes"] = frame["end_minute"] - frame["start_minute"]
        frame["active"] = frame["status"].isin(ACTIVE_STATUSES)
        frame["weekday"] = pd.Categorical(
            frame["booking_date"].dt.day_name(), categories=WEEKDAYS, ordered=True
        )
        frame["start_hour"] = frame["start_minute"] // 60
        frame["course"] = frame["course"].fillna(NO_COURSE_LABEL)
        return frame

    @staticmethod
    def _minutes(series: pd.Series) -> pd.Series:
        parts = series.str.split(":", expand=True).astype(int)
        return parts[0] * 60 + parts[1]
