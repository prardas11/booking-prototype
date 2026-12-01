"""No-show rates by resource type, department or course (FR-24, BR-38).

Covers students only: the attendee of each booking must have the Student role.
Takes a frame from ``BookingFrame.bookings_frame`` (no user identifiers) and
returns new tables. No permission checks here; see AnalyticsService.
"""

from datetime import date
from typing import Literal

import pandas as pd

import config

_RECORDED = ("Attended", "No-show")


class NoShowMetrics:
    @staticmethod
    def overall_rate(frame: pd.DataFrame, today: date) -> float:
        """No-shows / past student bookings with attendance recorded, across the whole period."""
        past = NoShowMetrics._past(frame, today)
        recorded = int(past["status"].isin(_RECORDED).sum())
        return int((past["status"] == "No-show").sum()) / recorded if recorded else 0.0

    @staticmethod
    def rates_by_group(
        frame: pd.DataFrame,
        group_by: Literal["resource_type", "department", "course"],
        today: date,
        groups: list[str] | None = None,
    ) -> pd.DataFrame:
        """No-show rate per group for past student bookings, highest first.

        The rate is no-shows / bookings with attendance recorded (Attended or
        No-show); past bookings still marked Booked count as "not recorded".
        Groups with fewer than SUPPRESSION_THRESHOLD recorded bookings, including
        none, show "suppressed" in every figure and are listed last.
        """
        past = NoShowMetrics._past(frame, today)
        counts = (
            pd.DataFrame(
                {
                    group_by: past[group_by],
                    "recorded": past["status"].isin(_RECORDED),
                    "no_shows": past["status"] == "No-show",
                    "not_recorded": past["status"] == "Booked",
                }
            )
            .groupby(group_by)[["recorded", "no_shows", "not_recorded"]]
            .sum()
        )
        if groups is not None:
            counts = counts.reindex(sorted(set(groups) | set(counts.index)), fill_value=0)
        counts = counts.astype(int)
        counts["no_show_rate"] = counts["no_shows"] / counts["recorded"].where(counts["recorded"] > 0)
        counts["small"] = counts["recorded"] < config.SUPPRESSION_THRESHOLD
        counts = counts.reset_index().sort_values(
            ["small", "no_show_rate", group_by], ascending=[True, False, True]
        )
        figures = ["recorded", "no_shows", "not_recorded", "no_show_rate"]
        table = counts.astype(object)
        table.loc[counts["small"], figures] = config.SUPPRESSED_LABEL
        return table[[group_by, *figures]].reset_index(drop=True)

    @staticmethod
    def _past(frame: pd.DataFrame, today: date) -> pd.DataFrame:
        """Past bookings whose attendee is a student."""
        is_past = frame["booking_date"] < pd.Timestamp(today)
        return frame[is_past & (frame["attendee_role"] == "Student")]
