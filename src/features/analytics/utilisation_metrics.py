"""Resource utilisation and pressure-week tables."""

from datetime import timedelta

import pandas as pd

import config
from features.analytics.usage_metrics import UsageMetrics
from features.bookings.slot_calendar import SlotCalendar
from models.date_range import DateRange
from models.resource import Resource


class UtilisationMetrics:
    @staticmethod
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

    @staticmethod
    def available_minutes(
        resource: Resource, period: DateRange, closures: list[tuple[str, int | None]]
    ) -> int:
        closed_days = {
            day for day, resource_id in closures if resource_id in (None, resource.resource_id)
        }
        daily = SlotCalendar.to_minutes(resource.close_time) - SlotCalendar.to_minutes(
            resource.open_time
        )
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

    @staticmethod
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
            occupied[resource_id] = occupied.get(
                resource_id, 0
            ) + UtilisationMetrics._occupied_minutes(
                list(zip(part["start_minute"], part["end_minute"]))
            )

        rows = []
        for resource in resources:
            available = UtilisationMetrics.available_minutes(resource, period, list(closures))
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

    @staticmethod
    def pressure_weeks(
        frame: pd.DataFrame,
        period: DateRange | None = None,
        multiplier: float = config.PRESSURE_WEEK_MULTIPLIER,
    ) -> pd.DataFrame:
        """Weeks whose active bookings exceed multiplier x the median week (FR-21)."""
        weekly = UsageMetrics.booking_trends(frame, "W")[["period_start", "active_bookings"]]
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
