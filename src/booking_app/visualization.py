"""Charts for the analytics pages (T4-02).

Values are written on bar charts and each line has its own marker and
line style, so no chart relies on colour alone (NFR-06). Each function
returns a matplotlib Figure for a page to show with ``st.pyplot(fig)``.
"""
import pandas as pd
from matplotlib.figure import Figure

COLOURS = ["#257de0", "#f47230", "#00b894"]  # blue, orange, aqua
MARKERS = ["o", "s", "^"]
LINE_STYLES = ["-", "--", ":"]


def bar_chart(frame, label_column, value_column, title) -> Figure:
    """Horizontal bars with each value written beside its bar."""
    values = pd.to_numeric(frame[value_column], errors="coerce")  # "suppressed" -> NaN

    fig = Figure(figsize=(7, 4))
    ax = fig.add_subplot()
    bars = ax.barh(frame[label_column], values.fillna(0), color=COLOURS[0])
    ax.bar_label(bars, labels=[str(v) for v in frame[value_column]], padding=4)
    ax.invert_yaxis()  # first row at the top
    ax.set_title(title)
    ax.set_xlabel(value_column)
    fig.tight_layout()
    return fig


def line_chart(frame, x_column, value_columns, title) -> Figure:
    """One line per column, each with its own colour, marker and line style."""
    fig = Figure(figsize=(7, 4))
    ax = fig.add_subplot()
    for column, colour, marker, style in zip(value_columns, COLOURS, MARKERS, LINE_STYLES):
        ax.plot(frame[x_column], frame[column], label=column,
                color=colour, marker=marker, linestyle=style)
    ax.set_title(title)
    ax.set_xlabel(x_column)
    ax.set_ylim(bottom=0)
    ax.legend()
    fig.tight_layout()
    return fig
