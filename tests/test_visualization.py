import matplotlib.pyplot as plt
import pandas as pd
import pytest
from matplotlib.figure import Figure

from booking_app import analytics, visualization


@pytest.fixture
def frame():
    rows = [
        {"booking_date": f"2025-09-{day:02d}", "start_time": "10:00", "end_time": "11:00",
         "status": "Booked", "resource_id": 1, "resource_name": "Room 1",
         "resource_type": "Study Room", "department": "Engineering", "course": None}
        for day in range(1, 29)
    ]
    return analytics.bookings_frame(rows)


@pytest.mark.parametrize("dark", [False, True])
def test_every_chart_builds_a_figure(frame, dark):
    utilisation = pd.DataFrame(
        {"resource_name": ["A", "B"], "utilisation": [0.5, 0.1], "underused": [False, True]}
    )
    figures = [
        visualization.horizontal_bars(["A", "B"], [3, 1], dark=dark),
        visualization.vertical_bars(["Mon", "Tue"], [3, 1], dark=dark),
        visualization.utilisation_chart(utilisation, 0.2, dark=dark),
        visualization.trend_chart(analytics.pressure_weeks(frame), dark=dark),
        visualization.trend_chart(analytics.pressure_weeks(analytics.bookings_frame([])), dark=dark),
        visualization.heatmap(analytics.day_hour_matrix(frame), dark=dark),
    ]
    for fig in figures:
        assert isinstance(fig, Figure)
        plt.close(fig)
