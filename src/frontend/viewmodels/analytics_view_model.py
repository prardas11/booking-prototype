"""Presentation-facing summaries of analytics for the dashboard."""

from dataclasses import dataclass

import pandas as pd

import config
from endpoints.endpoints import Endpoints
from models.date_range import DateRange
from models.user import User


@dataclass(frozen=True)
class AnalyticsSnapshot:
    period: DateRange
    total_bookings: int
    active_bookings: int
    cancelled_bookings: int
    cancellation_rate: float
    mean_utilisation: float
    underused_resources: int
    resource_count: int
    pressure_weeks: int
    top_resources: pd.DataFrame


class AnalyticsViewModel:
    def __init__(self, api: Endpoints) -> None:
        self.api = api

    def snapshot(self, user: User, period: DateRange, top: int = 6) -> AnalyticsSnapshot:
        """Headline figures for a period (Learning Resources Manager only)."""
        report = self.api.analytics_report(user, period)
        summary = report.summary
        utilisation = report.utilisation
        weeks = report.pressure_weeks
        return AnalyticsSnapshot(
            period=period,
            total_bookings=int(summary["total_bookings"]),
            active_bookings=int(summary["active_bookings"]),
            cancelled_bookings=int(summary["cancelled_bookings"]),
            cancellation_rate=float(summary["cancellation_rate"]),
            mean_utilisation=(
                float(utilisation["utilisation"].mean()) if not utilisation.empty else 0.0
            ),
            underused_resources=(
                int(utilisation["underused"].sum()) if not utilisation.empty else 0
            ),
            resource_count=len(utilisation),
            pressure_weeks=int(weeks["pressure_week"].sum()) if not weeks.empty else 0,
            top_resources=report.resource_frequency.head(top),
        )

    @staticmethod
    def underused_threshold() -> float:
        return config.UNDERUSED_THRESHOLD

    @staticmethod
    def pressure_multiplier() -> float:
        return config.PRESSURE_WEEK_MULTIPLIER
