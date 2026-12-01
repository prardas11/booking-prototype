"""Analytics report: one table per chart or export."""

from dataclasses import dataclass, field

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
    # No-show rate tables keyed by grouping, and the period's overall rate (FR-24).
    no_show_rates: dict[str, pd.DataFrame] = field(default_factory=dict)
    no_show_overall: float = 0.0
    # Student demand for special-access resources (FR-25).
    special_access: pd.DataFrame = field(default_factory=pd.DataFrame)
    special_access_students: pd.DataFrame = field(default_factory=pd.DataFrame)
