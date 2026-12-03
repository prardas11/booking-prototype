import matplotlib.pyplot as plt
import pandas as pd
import pytest
from matplotlib.figure import Figure
from features.analytics.booking_frame import BookingFrame
from features.analytics.usage_metrics import UsageMetrics
from features.analytics.utilisation_metrics import UtilisationMetrics
from frontend.chart_renderer import ChartRenderer


@pytest.fixture
def frame():
    rows = [
        {
            "booking_date": f"2025-09-{day:02d}",
            "start_time": "10:00",
            "end_time": "11:00",
            "status": "Booked",
            "resource_id": 1,
            "resource_name": "Room 1",
            "resource_type": "Study Room",
            "department": "Engineering",
            "course": None,
        }
        for day in range(1, 29)
    ]
    return BookingFrame.bookings_frame(rows)


@pytest.mark.parametrize("dark", [False, True])
def test_every_chart_builds_a_figure(frame, dark):
    utilisation = pd.DataFrame(
        {"resource_name": ["A", "B"], "utilisation": [0.5, 0.1], "underused": [False, True]}
    )
    figures = [
        ChartRenderer.horizontal_bars(["A", "B"], [3, 1], dark=dark),
        ChartRenderer.vertical_bars(["Mon", "Tue"], [3, 1], dark=dark),
        ChartRenderer.utilisation_chart(utilisation, 0.2, dark=dark),
        ChartRenderer.trend_chart(UtilisationMetrics.pressure_weeks(frame), dark=dark),
        ChartRenderer.trend_chart(
            UtilisationMetrics.pressure_weeks(BookingFrame.bookings_frame([])), dark=dark
        ),
        ChartRenderer.heatmap(UsageMetrics.day_hour_matrix(frame), dark=dark),
    ]
    for fig in figures:
        assert isinstance(fig, Figure)
        plt.close(fig)


# T4-02: every chart conveys its values or status as text, not colour alone (NFR-06).


def chart_text(fig):
    return [t.get_text().strip() for t in fig.axes[0].texts]


def test_horizontal_bars_write_each_value():
    fig = ChartRenderer.horizontal_bars(["Room 1", "Lab 1"], [412, 38])

    assert {"412", "38"} <= set(chart_text(fig))
    plt.close(fig)


def test_vertical_bars_write_each_value():
    fig = ChartRenderer.vertical_bars(["Mon", "Tue", "Wed"], [120, 95, 0])

    assert {"120", "95", "0"} <= set(chart_text(fig))
    plt.close(fig)


def test_underused_resources_are_labelled_in_text():
    table = pd.DataFrame(
        {"resource_name": ["A", "B"], "utilisation": [0.5, 0.1], "underused": [False, True]}
    )
    fig = ChartRenderer.utilisation_chart(table, 0.2)

    labels = chart_text(fig)
    assert sum("underused" in label for label in labels) == 1
    plt.close(fig)


def test_pressure_weeks_are_labelled_in_text():
    rows = []
    for week_start, count in (
        ("2025-09-01", 4),
        ("2025-09-08", 4),
        ("2025-09-15", 4),
        ("2025-09-22", 10),
    ):
        rows += [
            {
                "booking_date": week_start,
                "start_time": "10:00",
                "end_time": "11:00",
                "status": "Booked",
                "resource_id": 1,
                "resource_name": "Room 1",
                "resource_type": "Study Room",
                "department": "Engineering",
                "course": None,
            }
        ] * count
    fig = ChartRenderer.trend_chart(
        UtilisationMetrics.pressure_weeks(BookingFrame.bookings_frame(rows))
    )

    assert sum("pressure" in label and "limit" not in label for label in chart_text(fig)) == 1
    plt.close(fig)


def test_heatmap_writes_each_count_in_its_cell(frame):
    matrix = UsageMetrics.day_hour_matrix(frame)
    fig = ChartRenderer.heatmap(matrix)

    assert len(chart_text(fig)) == matrix.size
    plt.close(fig)


def test_vertical_bars_emphasise_peaks_at_least_double_the_median():
    # Median is 125, so the peak cutoff is 250.
    fig = ChartRenderer.vertical_bars(["Mon", "Tue", "Wed", "Thu"], [100, 300, 150, 100])
    colours = [bar.get_facecolor() for bar in fig.axes[0].patches]

    assert colours[1] != colours[0]  # 300 is a peak
    assert colours[2] == colours[0]  # 150 is not
    assert colours[3] == colours[0]
    plt.close(fig)


def _rates_table():
    return pd.DataFrame(
        {
            "department": ["Arts", "Engineering", "Business"],
            "recorded": [20, 40, "suppressed"],
            "no_shows": [6, 4, "suppressed"],
            "not_recorded": [10, 30, "suppressed"],
            "no_show_rate": [0.3, 0.1, "suppressed"],
        }
    )


def test_no_show_chart_writes_each_rate_and_the_overall_rate():
    fig = ChartRenderer.no_show_chart(_rates_table(), "department", overall_rate=0.2)

    labels = " ".join(chart_text(fig))
    assert "30.0%" in labels and "10.0%" in labels
    assert "overall 20%" in labels
    plt.close(fig)


def test_no_show_chart_labels_suppressed_groups_with_no_bar():
    fig = ChartRenderer.no_show_chart(_rates_table(), "department", overall_rate=0.2)

    assert "suppressed" in chart_text(fig)
    assert fig.axes[0].patches[2].get_width() == 0
    plt.close(fig)


def _special_table():
    return pd.DataFrame(
        {
            "department": ["Biology labs", "Biology labs", "Chemistry"],
            "resource_name": ["Biology Lab 2", "Biology Lab 1", "Fume Hood"],
            "eligible_students": [10, 10, 3],
            "student_bookings": [30, 10, 0],
            "bookings_per_student": [3.0, 1.0, 0.0],
        }
    )


def test_special_access_chart_groups_resources_under_department_headings():
    fig = ChartRenderer.special_access_chart(_special_table())

    ticks = [t.get_text() for t in fig.axes[0].get_yticklabels()]
    headings = [t.get_text() for t in fig.axes[0].texts if t.get_fontweight() == "bold"]
    assert "3.0" in chart_text(fig)
    assert ticks == ["Biology Lab 2", "Biology Lab 1", "Fume Hood"]  # top to bottom
    assert headings == ["Biology labs", "Chemistry"]
    plt.close(fig)


def test_special_access_chart_shows_zero_demand_as_a_value():
    fig = ChartRenderer.special_access_chart(_special_table())

    assert "0.0" in chart_text(fig)
    assert fig.axes[0].patches[2].get_width() == 0
    plt.close(fig)


def test_special_access_students_chart_writes_every_count():
    table = pd.DataFrame(
        {"department": ["Chemistry", "Biology labs"], "eligible_students": [40, 3]}
    )
    fig = ChartRenderer.special_access_students_chart(table)

    assert {"40", "3"} <= set(chart_text(fig))
    plt.close(fig)
