"""pandas tables for analytics and reports, with privacy suppression.

Every function takes a frame from ``bookings_frame`` (which never contains user
identifiers) and returns a new table. No permission checks here; see
services/analytics_service.py.
"""

from datetime import timedelta
from typing import Literal

import pandas as pd

from booking_app import config
from booking_app.models import ACTIVE_STATUSES, DateRange, Resource
from booking_app.validation import to_minutes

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
    "course",
]


def _minutes(series: pd.Series) -> pd.Series:
    parts = series.str.split(":", expand=True).astype(int)
    return parts[0] * 60 + parts[1]


def bookings_frame(rows: list[dict]) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=_COLUMNS)
    frame["booking_date"] = pd.to_datetime(frame["booking_date"])
    frame["start_minute"] = _minutes(frame["start_time"]) if len(frame) else pd.Series(dtype=int)
    frame["end_minute"] = _minutes(frame["end_time"]) if len(frame) else pd.Series(dtype=int)
    frame["minutes"] = frame["end_minute"] - frame["start_minute"]
    frame["active"] = frame["status"].isin(ACTIVE_STATUSES)
    frame["weekday"] = pd.Categorical(
        frame["booking_date"].dt.day_name(), categories=WEEKDAYS, ordered=True
    )
    frame["start_hour"] = frame["start_minute"] // 60
    frame["course"] = frame["course"].fillna(NO_COURSE_LABEL)
    return frame


def summary(frame: pd.DataFrame) -> dict[str, float]:
    total = len(frame)
    cancelled = int((frame["status"] == "Cancelled").sum())
    return {
        "total_bookings": total,
        "active_bookings": int(frame["active"].sum()),
        "cancelled_bookings": cancelled,
        "cancellation_rate": cancelled / total if total else 0.0,
    }


def resource_frequency(frame: pd.DataFrame) -> pd.DataFrame:
    """Active bookings per resource, most booked first (FR-12)."""
    active = frame[frame["active"]]
    table = (
        active.groupby(["resource_name", "resource_type"], observed=True)
        .size()
        .reset_index(name="active_bookings")
        .sort_values(["active_bookings", "resource_name"], ascending=[False, True])
        .reset_index(drop=True)
    )
    return table


def busiest_days(frame: pd.DataFrame) -> pd.DataFrame:
    active = frame[frame["active"]]
    counts = active.groupby("weekday", observed=False).size().reindex(WEEKDAYS, fill_value=0)
    return counts.rename_axis("weekday").reset_index(name="active_bookings")


def busiest_hours(frame: pd.DataFrame) -> pd.DataFrame:
    """Active bookings by the hour they start in, across opening hours."""
    opening = int(config.OPENING_TIME[:2])
    closing = int(config.CLOSING_TIME[:2])
    hours = range(opening, closing)
    active = frame[frame["active"]]
    counts = active.groupby("start_hour").size().reindex(hours, fill_value=0)
    table = counts.rename_axis("start_hour").reset_index(name="active_bookings")
    table["time"] = table["start_hour"].map(lambda h: f"{h:02d}:00")
    return table[["time", "active_bookings"]]


def day_hour_matrix(frame: pd.DataFrame) -> pd.DataFrame:
    """Active bookings by weekday (rows) and start hour (columns)."""
    opening = int(config.OPENING_TIME[:2])
    closing = int(config.CLOSING_TIME[:2])
    active = frame[frame["active"]]
    matrix = (
        active.pivot_table(
            index="weekday", columns="start_hour", values="status", aggfunc="count",
            observed=False,
        )
        .reindex(index=WEEKDAYS, columns=range(opening, closing))
        .fillna(0)
        .astype(int)
    )
    matrix.columns = [f"{h:02d}:00" for h in matrix.columns]
    return matrix


def cancellation_summary(frame: pd.DataFrame) -> pd.DataFrame:
    """Cancelled count and rate overall and per resource type (FR-13)."""
    def _row(label: str, part: pd.DataFrame) -> dict:
        total = len(part)
        cancelled = int((part["status"] == "Cancelled").sum())
        return {
            "group": label,
            "total_bookings": total,
            "cancelled_bookings": cancelled,
            "cancellation_rate": cancelled / total if total else 0.0,
        }

    rows = [_row("All resources", frame)]
    for resource_type, part in sorted(frame.groupby("resource_type"), key=lambda p: p[0]):
        rows.append(_row(resource_type, part))
    return pd.DataFrame(rows)


def _occupied_minutes(intervals: list[tuple[int, int]]) -> int:
    """Length of the union of intervals, so shared session places count once."""
    total = 0
    current_start = current_end = None
    for start, end in sorted(intervals):
        if current_end is None or start > current_end:
            if current_end is not None:
                total += current_end - current_start
            current_start, current_end = start, end
        else:
            current_end = max(current_end, end)
    if current_end is not None:
        total += current_end - current_start
    return total


def available_minutes(
    resource: Resource, period: DateRange, closures: list[tuple[str, int | None]]
) -> int:
    closed_days = {
        day for day, resource_id in closures if resource_id in (None, resource.resource_id)
    }
    daily = to_minutes(resource.close_time) - to_minutes(resource.open_time)
    total = 0
    for offset in range(period.days):
        day = period.start + timedelta(days=offset)
        open_that_day = resource.weekend_open if day.weekday() >= 5 else resource.weekday_open
        if not open_that_day:
            continue
        if day.isoformat() in closed_days:
            continue
        total += daily
    return total


def resource_utilisation(
    frame: pd.DataFrame,
    resources: list[Resource],
    period: DateRange,
    closures: list[tuple[str, int | None]] = (),
    threshold: float = config.UNDERUSED_THRESHOLD,
) -> pd.DataFrame:
    """Occupied active minutes / available opening minutes per resource (BR-26, BR-27)."""
    active = frame[frame["active"]]
    occupied: dict[int, int] = {}
    for (resource_id, _), part in active.groupby(["resource_id", "booking_date"]):
        occupied[resource_id] = occupied.get(resource_id, 0) + _occupied_minutes(
            list(zip(part["start_minute"], part["end_minute"]))
        )

    rows = []
    for resource in resources:
        available = available_minutes(resource, period, list(closures))
        used = occupied.get(resource.resource_id, 0)
        rate = used / available if available else 0.0
        rows.append(
            {
                "resource_name": resource.name,
                "resource_type": resource.resource_type,
                "booked_minutes": used,
                "available_minutes": available,
                "utilisation": rate,
                "underused": rate < threshold,
            }
        )
    table = pd.DataFrame(rows)
    if table.empty:
        return table
    return table.sort_values("utilisation", ascending=False).reset_index(drop=True)


def booking_trends(frame: pd.DataFrame, frequency: Literal["D", "W"] = "W") -> pd.DataFrame:
    """Active and cancelled bookings per day or per week starting Monday (FR-15)."""
    if frame.empty:
        return pd.DataFrame(columns=["period_start", "active_bookings", "cancelled_bookings"])
    if frequency == "W":
        # Weeks ending Sunday, labelled by their Monday.
        period_start = frame["booking_date"].dt.to_period("W-SUN").dt.start_time
    else:
        period_start = frame["booking_date"]
    keyed = frame.assign(
        period_start=period_start, cancelled=frame["status"] == "Cancelled"
    )
    table = (
        keyed.groupby("period_start")
        .agg(active_bookings=("active", "sum"), cancelled_bookings=("cancelled", "sum"))
        .reset_index()
    )
    table[["active_bookings", "cancelled_bookings"]] = table[
        ["active_bookings", "cancelled_bookings"]
    ].astype(int)
    return table


def pressure_weeks(
    frame: pd.DataFrame,
    period: DateRange | None = None,
    multiplier: float = config.PRESSURE_WEEK_MULTIPLIER,
) -> pd.DataFrame:
    """Weeks whose active bookings exceed multiplier x the median week (FR-21)."""
    weekly = booking_trends(frame, "W")[["period_start", "active_bookings"]]
    if period is None:
        if frame.empty:
            return weekly.assign(pressure_week=pd.Series(dtype=bool))
        start = frame["booking_date"].min().date()
        end = frame["booking_date"].max().date()
    else:
        start, end = period.start, period.end

    first_week = pd.Timestamp(start) - pd.Timedelta(days=start.weekday())
    last_week = pd.Timestamp(end) - pd.Timedelta(days=end.weekday())
    week_starts = pd.date_range(first_week, last_week, freq="W-MON")
    weekly = (
        weekly.set_index("period_start")
        .reindex(week_starts, fill_value=0)
        .rename_axis("period_start")
        .reset_index()
    )
    limit = weekly["active_bookings"].median() * multiplier
    weekly = weekly.rename(columns={"period_start": "week_start"})
    weekly["pressure_limit"] = limit
    weekly["pressure_week"] = weekly["active_bookings"] > limit
    return weekly


def suppress_small(values: pd.Series, threshold: int = config.SUPPRESSION_THRESHOLD) -> pd.Series:
    """Counts below the threshold become 'suppressed', never 0 (BR-30)."""
    return values.astype(object).where(values >= threshold, config.SUPPRESSED_LABEL)


def privacy_safe_group_summary(
    frame: pd.DataFrame,
    group_by: Literal["department", "course"],
    groups: list[str] | None = None,
) -> pd.DataFrame:
    """Active and cancelled bookings per department or course, small groups suppressed (FR-22)."""
    grouped = frame.groupby(group_by)
    counts = pd.DataFrame(
        {
            "total_bookings": grouped.size(),
            "active_bookings": grouped["active"].sum().astype(int),
            "cancelled_bookings": grouped["status"].apply(
                lambda s: int((s == "Cancelled").sum())
            ),
        }
    )
    if groups is not None:
        counts = counts.reindex(groups, fill_value=0)
    counts = counts.sort_values("active_bookings", ascending=False)
    small = counts["total_bookings"] < config.SUPPRESSION_THRESHOLD
    table = counts.astype(object)
    table.loc[small, :] = config.SUPPRESSED_LABEL
    # A large group can still hold a small active or cancelled count.
    for column in ("active_bookings", "cancelled_bookings"):
        large = ~small
        table.loc[large, column] = suppress_small(counts.loc[large, column])
    return table.rename_axis(group_by).reset_index()
