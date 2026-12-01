"""Usage tables: summary, frequency, busiest times, cancellations and trends.

Every method takes a frame from ``BookingFrame.bookings_frame`` and returns a new
table. No permission checks here; see AnalyticsService.
"""

from typing import Literal

import pandas as pd

import config
from features.analytics.booking_frame import WEEKDAYS


class UsageMetrics:
    @staticmethod
    def summary(frame: pd.DataFrame) -> dict[str, float]:
        total = len(frame)
        cancelled = int((frame["status"] == "Cancelled").sum())
        return {
            "total_bookings": total,
            "active_bookings": int(frame["active"].sum()),
            "cancelled_bookings": cancelled,
            "cancellation_rate": cancelled / total if total else 0.0,
        }

    @staticmethod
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

    @staticmethod
    def busiest_days(frame: pd.DataFrame) -> pd.DataFrame:
        active = frame[frame["active"]]
        counts = active.groupby("weekday", observed=False).size().reindex(WEEKDAYS, fill_value=0)
        return counts.rename_axis("weekday").reset_index(name="active_bookings")

    @staticmethod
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

    @staticmethod
    def day_hour_matrix(frame: pd.DataFrame) -> pd.DataFrame:
        """Active bookings by weekday (rows) and start hour (columns)."""
        opening = int(config.OPENING_TIME[:2])
        closing = int(config.CLOSING_TIME[:2])
        active = frame[frame["active"]]
        matrix = (
            active.pivot_table(
                index="weekday",
                columns="start_hour",
                values="status",
                aggfunc="count",
                observed=False,
            )
            .reindex(index=WEEKDAYS, columns=range(opening, closing))
            .fillna(0)
            .astype(int)
        )
        matrix.columns = [f"{h:02d}:00" for h in matrix.columns]
        return matrix

    @staticmethod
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

    @staticmethod
    def booking_trends(frame: pd.DataFrame, frequency: Literal["D", "W"] = "W") -> pd.DataFrame:
        """Active and cancelled bookings per day or per week starting Monday (FR-15)."""
        if frame.empty:
            return pd.DataFrame(columns=["period_start", "active_bookings", "cancelled_bookings"])
        if frequency == "W":
            # Weeks ending Sunday, labelled by their Monday.
            period_start = frame["booking_date"].dt.to_period("W-SUN").dt.start_time
        else:
            period_start = frame["booking_date"]
        keyed = frame.assign(period_start=period_start, cancelled=frame["status"] == "Cancelled")
        table = (
            keyed.groupby("period_start")
            .agg(active_bookings=("active", "sum"), cancelled_bookings=("cancelled", "sum"))
            .reset_index()
        )
        table[["active_bookings", "cancelled_bookings"]] = table[
            ["active_bookings", "cancelled_bookings"]
        ].astype(int)
        return table
