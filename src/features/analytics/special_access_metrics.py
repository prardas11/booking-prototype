"""Special-access resources (FR-25, BR-39). Students only.

A resource is special when its department has a special-access list (BR-37):
only students on that list may book it. Figures are shown for every
department, however small its list, as agreed for these charts. No
permission checks here; see AnalyticsService.
"""

import pandas as pd

from models.resource import Resource

COLUMNS = [
    "department",
    "resource_name",
    "eligible_students",
    "student_bookings",
    "bookings_per_student",
]


class SpecialAccessMetrics:
    @staticmethod
    def students_by_department(eligible: dict[str, int]) -> pd.DataFrame:
        """Students who can book each special department's resources, most first."""
        table = pd.DataFrame(
            {"department": list(eligible), "eligible_students": list(eligible.values())},
            columns=["department", "eligible_students"],
        )
        return table.sort_values(
            ["eligible_students", "department"], ascending=[False, True]
        ).reset_index(drop=True)

    @staticmethod
    def demand(
        frame: pd.DataFrame, resources: list[Resource], eligible: dict[str, int]
    ) -> pd.DataFrame:
        """Active student bookings per special resource, per student listed for it.

        ``eligible`` maps each special department to its number of listed students.
        A department with no listed students gets 0 bookings per student.
        """
        special = [resource for resource in resources if resource.department in eligible]
        if not special:
            return pd.DataFrame(columns=COLUMNS)
        student_bookings = frame[frame["active"] & (frame["attendee_role"] == "Student")]
        counts = student_bookings.groupby("resource_id").size()
        table = pd.DataFrame(
            {
                "department": [resource.department for resource in special],
                "resource_name": [resource.name for resource in special],
                "eligible_students": [eligible[resource.department] for resource in special],
                "student_bookings": [int(counts.get(resource.resource_id, 0)) for resource in special],
            }
        )
        listed = table["eligible_students"].where(table["eligible_students"] > 0)
        table["bookings_per_student"] = (table["student_bookings"] / listed).fillna(0.0)
        return table.sort_values(
            ["bookings_per_student", "resource_name"], ascending=[False, True]
        ).reset_index(drop=True)[COLUMNS]
