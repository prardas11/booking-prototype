"""Small-group suppression for department and course summaries (BR-30)."""

from typing import Literal

import pandas as pd

import config


class PrivacyFilter:
    @staticmethod
    def suppress_small(
        values: pd.Series, threshold: int = config.SUPPRESSION_THRESHOLD
    ) -> pd.Series:
        """Counts below the threshold become 'suppressed', never 0 (BR-30)."""
        return values.astype(object).where(values >= threshold, config.SUPPRESSED_LABEL)

    @staticmethod
    def privacy_safe_group_summary(
        frame: pd.DataFrame,
        group_by: Literal["department", "course"],
        groups: list[str] | None = None,
    ) -> pd.DataFrame:
        """Active and cancelled bookings per department or course, small groups suppressed (FR-22)."""
        if frame.empty:
            columns = [
                group_by,
                "total_bookings",
                "active_bookings",
                "cancelled_bookings",
            ]
            if groups is None:
                return pd.DataFrame(columns=columns)
            return pd.DataFrame(
                {
                    group_by: groups,
                    "total_bookings": config.SUPPRESSED_LABEL,
                    "active_bookings": config.SUPPRESSED_LABEL,
                    "cancelled_bookings": config.SUPPRESSED_LABEL,
                }
            )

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
            table.loc[large, column] = PrivacyFilter.suppress_small(counts.loc[large, column])
        return table.rename_axis(group_by).reset_index()
