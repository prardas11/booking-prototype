"""T4-02: charts show values and symbols, not colour alone (NFR-06)."""
import pandas as pd

from booking_app.visualization import bar_chart, line_chart

RESOURCES = pd.DataFrame(
    {"resource": ["Study Room 1", "Computer Lab 1", "Group-work Space 2"],
     "bookings": [412, 388, "suppressed"]}
)
TRENDS = pd.DataFrame(
    {"week": ["01 Sep", "08 Sep", "15 Sep"],
     "Booked": [180, 210, 240],
     "Cancelled": [20, 25, 18]}
)


def chart_text(fig):
    return [t.get_text() for t in fig.axes[0].texts]


def test_bar_chart_has_title_and_axis_label():
    ax = bar_chart(RESOURCES, "resource", "bookings", "Most-booked resources").axes[0]

    assert ax.get_title() == "Most-booked resources"
    assert ax.get_xlabel() == "bookings"


def test_bar_chart_writes_each_value_on_the_chart():
    text = chart_text(bar_chart(RESOURCES, "resource", "bookings", "Most-booked"))

    assert ["412", "388", "suppressed"] == text


def test_suppressed_value_has_no_bar():
    ax = bar_chart(RESOURCES, "resource", "bookings", "Most-booked").axes[0]

    assert ax.patches[2].get_width() == 0


def test_line_chart_gives_each_series_its_own_marker_and_line_style():
    lines = line_chart(TRENDS, "week", ["Booked", "Cancelled"], "Bookings per week").axes[0].get_lines()

    assert lines[0].get_marker() != lines[1].get_marker()
    assert lines[0].get_linestyle() != lines[1].get_linestyle()


def test_line_chart_names_each_series_in_a_legend():
    ax = line_chart(TRENDS, "week", ["Booked", "Cancelled"], "Bookings per week").axes[0]

    assert [t.get_text() for t in ax.get_legend().get_texts()] == ["Booked", "Cancelled"]
