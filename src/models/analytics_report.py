"""Analytics report: one table per chart or export."""

from dataclasses import dataclass

import pandas as pd

from models.date_range import DateRange


@dataclass(frozen=True)
class AnalyticsReport:
    period: DateRange
    summary: dict
    resource_frequency: pd.DataFrame
    busiest_days: pd.DataFrame
    busiest_hours: pd.DataFrame
    day_hour_matrix: pd.DataFrame
    cancellations: pd.DataFrame
    utilisation: pd.DataFrame
    trends: pd.DataFrame
    pressure_weeks: pd.DataFrame
    departments: pd.DataFrame
    courses: pd.DataFrame
