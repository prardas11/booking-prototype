"""matplotlib figures for the analytics page.

Colours come from a CVD-validated reference palette with separate light and
dark steps. No chart relies on colour alone (T4-02, NFR-06): bar values and
heatmap counts are written as text, and status (underused, pressure week) has
a text label as well as a colour. Every chart is paired with a table on the page.
"""

from dataclasses import dataclass

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.dates import DateFormatter  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.ticker import MaxNLocator, PercentFormatter  # noqa: E402

PEAK_FACTOR = 2  # vertical bars at least this many times the median are emphasised as peaks


@dataclass(frozen=True)
class Theme:
    series: str
    series_muted: str
    series_2: str
    status_serious: str
    text: str
    text_secondary: str
    grid: str
    surface: str
    sequential: tuple[str, ...]


LIGHT = Theme(
    series="#684278",
    series_muted="#D1BBDD",
    series_2="#D19A00",
    status_serious="#dc3c3d",
    text="#2B2630",
    text_secondary="#665E6B",
    grid="#E7E1EA",
    surface="#FFFFFF",
    sequential=(
        "#F7F2F9",
        "#E6D9EB",
        "#D1BBDD",
        "#B99CC9",
        "#9C79AF",
        "#805B96",
        "#684278",
        "#552D62",
    ),
)
DARK = Theme(
    series="#B99CC9",
    series_muted="#5E436C",
    series_2="#E8BE55",
    status_serious="#eb6263",
    text="#efefef",
    text_secondary="#9c9c9c",
    grid="#303030",
    surface="#0E1117",
    sequential=(
        "#34283B",
        "#493653",
        "#5E436C",
        "#775786",
        "#906CA0",
        "#AA84BA",
        "#C6A7D3",
        "#E6D9EB",
    ),
)


class ChartRenderer:
    @staticmethod
    def theme_for(dark: bool) -> Theme:
        return DARK if dark else LIGHT

    @staticmethod
    def _figure(theme: Theme, height: float = 3.6, width: float = 8.0):
        fig, ax = plt.subplots(figsize=(width, height), dpi=110)
        fig.patch.set_alpha(0)
        ax.set_facecolor("none")
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(theme.grid)
        ax.tick_params(colors=theme.text_secondary, labelsize=9, length=0, pad=6)
        ax.grid(color=theme.grid, linewidth=0.8)
        ax.set_axisbelow(True)
        return fig, ax

    @staticmethod
    def _finish(fig: Figure, ax, theme: Theme, xlabel: str = "", ylabel: str = "") -> Figure:
        if xlabel:
            ax.set_xlabel(xlabel, color=theme.text_secondary, fontsize=9, labelpad=8)
        if ylabel:
            ax.set_ylabel(ylabel, color=theme.text_secondary, fontsize=9, labelpad=8)
        fig.tight_layout()
        return fig

    @staticmethod
    def horizontal_bars(
        labels: list[str], values: list[float], *, dark: bool = False, xlabel: str = ""
    ) -> Figure:
        theme = ChartRenderer.theme_for(dark)
        fig, ax = ChartRenderer._figure(theme, height=max(2.4, 0.34 * len(labels) + 0.8))
        positions = range(len(labels))[::-1]
        ax.barh(list(positions), values, height=0.62, color=theme.series)
        ax.set_yticks(list(positions), labels)
        ax.tick_params(axis="y", colors=theme.text)
        ax.grid(axis="y", visible=False)
        peak = max(values, default=0)
        for y, value in zip(positions, values):
            ax.text(
                value + peak * 0.012,
                y,
                f"{value:,.0f}",
                va="center",
                color=theme.text,
                fontsize=9,
            )
        ax.set_xlim(0, peak * 1.1 if peak else 1)
        return ChartRenderer._finish(fig, ax, theme, xlabel=xlabel)

    @staticmethod
    def vertical_bars(
        labels: list[str], values: list[float], *, dark: bool = False, ylabel: str = ""
    ) -> Figure:
        """Bars with each value on top; peaks (at least 2 × the median) are emphasised."""
        theme = ChartRenderer.theme_for(dark)
        fig, ax = ChartRenderer._figure(theme, height=3.0)
        cutoff = PEAK_FACTOR * float(np.median(values)) if values else 0
        colours = [theme.series if v >= cutoff else theme.series_muted for v in values]
        bars = ax.bar(labels, values, width=0.7, color=colours)
        ax.bar_label(
            bars,
            labels=[f"{v:,.0f}" for v in values],
            padding=3,
            color=theme.text,
            fontsize=9,
        )
        ax.grid(axis="x", visible=False)
        ax.margins(y=0.15)
        if len(labels) > 14:
            ax.tick_params(axis="x", labelrotation=45)
        return ChartRenderer._finish(fig, ax, theme, ylabel=ylabel)

    @staticmethod
    def utilisation_chart(table: pd.DataFrame, threshold: float, *, dark: bool = False) -> Figure:
        """Utilisation per resource; underused bars are labelled, not just recoloured."""
        theme = ChartRenderer.theme_for(dark)
        fig, ax = ChartRenderer._figure(theme, height=max(2.4, 0.36 * len(table) + 0.9))
        positions = list(range(len(table)))[::-1]
        rates = (table["utilisation"] * 100).tolist()
        colours = [theme.status_serious if u else theme.series for u in table["underused"]]
        ax.barh(positions, rates, height=0.62, color=colours)
        ax.set_yticks(positions, table["resource_name"].tolist())
        ax.tick_params(axis="y", colors=theme.text)
        ax.grid(axis="y", visible=False)
        ax.xaxis.set_major_formatter(PercentFormatter(decimals=0))
        ax.axvline(threshold * 100, color=theme.text_secondary, linewidth=1, linestyle="--")
        # Name the threshold above the plot, so it never sits on a bar.
        ax.annotate(
            f"{threshold:.0%} threshold",
            (threshold * 100, 1),
            xycoords=("data", "axes fraction"),
            xytext=(0, 4),
            textcoords="offset points",
            ha="center",
            va="bottom",
            color=theme.text_secondary,
            fontsize=8.5,
        )
        peak = max(rates + [threshold * 100])
        for y, rate, under in zip(positions, rates, table["underused"]):
            label = f"{rate:.1f}%" + ("  ▼ underused" if under else "")
            ax.text(
                rate + peak * 0.012,
                y,
                label,
                va="center",
                fontsize=9,
                color=theme.status_serious if under else theme.text,
                fontweight="bold" if under else "normal",
            )
        ax.set_xlim(0, peak * 1.35)
        return ChartRenderer._finish(
            fig, ax, theme, xlabel="Utilisation (share of opening minutes)"
        )

    @staticmethod
    def trend_chart(weekly: pd.DataFrame, *, dark: bool = False) -> Figure:
        """Weekly active bookings with pressure weeks marked and labelled."""
        theme = ChartRenderer.theme_for(dark)
        fig, ax = ChartRenderer._figure(theme, height=3.2)
        if weekly.empty:
            return ChartRenderer._finish(fig, ax, theme)
        x = weekly["week_start"]
        y = weekly["active_bookings"]
        limit = weekly["pressure_limit"].iloc[0]
        ax.fill_between(x, y, color=theme.series, alpha=0.08, linewidth=0)
        ax.plot(
            x,
            y,
            color=theme.series,
            linewidth=2,
            marker="o",
            markersize=5,
            markeredgecolor=theme.surface,
            markeredgewidth=1.5,
            label="Active bookings",
        )
        ax.xaxis.set_major_formatter(DateFormatter("%d/%b/%Y"))
        ax.axhline(limit, color=theme.text_secondary, linewidth=1, linestyle="--")
        ax.annotate(
            f"pressure limit {limit:,.0f} (1.5 × median)",
            (1, limit),
            xycoords=("axes fraction", "data"),
            xytext=(0, 4),
            textcoords="offset points",
            ha="right",
            va="bottom",
            color=theme.text_secondary,
            fontsize=8.5,
        )
        # Name the latest week's value at the end of the line.
        ax.annotate(
            f"{y.iloc[-1]:,.0f}",
            (x.iloc[-1], y.iloc[-1]),
            xytext=(6, 0),
            textcoords="offset points",
            va="center",
            color=theme.text,
            fontsize=9,
        )
        pressure = weekly[weekly["pressure_week"]]
        if not pressure.empty:
            ax.scatter(
                pressure["week_start"],
                pressure["active_bookings"],
                s=80,
                color=theme.status_serious,
                zorder=3,
                edgecolors=theme.surface,
                linewidths=1.5,
            )
            for _, row in pressure.iterrows():
                ax.annotate(
                    "▲ pressure",
                    (row["week_start"], row["active_bookings"]),
                    textcoords="offset points",
                    xytext=(0, 8),
                    ha="center",
                    fontsize=9,
                    color=theme.text,
                    fontweight="bold",
                )
        ax.set_ylim(0, max(weekly["active_bookings"].max(), weekly["pressure_limit"].iloc[0]) * 1.2)
        ax.grid(axis="x", visible=False)
        fig.autofmt_xdate(rotation=30, ha="right")
        return ChartRenderer._finish(fig, ax, theme, ylabel="Active bookings per week")

    @staticmethod
    def heatmap(matrix: pd.DataFrame, *, dark: bool = False) -> Figure:
        """Weekday x start-hour grid; every cell shows its count, so no colour key is needed."""
        theme = ChartRenderer.theme_for(dark)
        fig, ax = ChartRenderer._figure(theme, height=3.2)
        ax.grid(False)
        ax.spines["bottom"].set_visible(False)
        cmap = LinearSegmentedColormap.from_list("seq", theme.sequential)
        rows, cols = matrix.shape
        image = ax.pcolormesh(matrix.values, cmap=cmap, edgecolors=theme.surface, linewidth=2)
        ax.set_xlim(0, cols)
        ax.set_ylim(rows, 0)  # Monday at the top
        # Write each count in its cell so the heatmap can be read without colour,
        # in dark text on light cells and light text on dark cells.
        for row, col in np.ndindex(matrix.shape):
            value = matrix.values[row, col]
            red, green, blue, _ = image.cmap(image.norm(value))
            light_cell = 0.2126 * red + 0.7152 * green + 0.0722 * blue > 0.5
            ax.text(
                col + 0.5,
                row + 0.5,
                f"{value:,.0f}",
                ha="center",
                va="center",
                fontsize=8,
                color="#191919" if light_cell else "#ffffff",
            )
        ax.set_xticks(np.arange(cols) + 0.5, list(matrix.columns))
        ax.set_yticks(np.arange(rows) + 0.5, [d[:3] for d in matrix.index])
        ax.tick_params(axis="y", colors=theme.text)
        ax.xaxis.tick_top()
        ax.set_xlabel("Start time", color=theme.text_secondary, fontsize=9, labelpad=8)
        ax.xaxis.set_label_position("top")
        fig.tight_layout()
        return fig

    @staticmethod
    def no_show_chart(
        table: pd.DataFrame, label_column: str, *, overall_rate: float, dark: bool = False
    ) -> Figure:
        """No-show rate per group against the overall rate; suppressed groups get text, no bar."""
        theme = ChartRenderer.theme_for(dark)
        fig, ax = ChartRenderer._figure(theme, height=max(2.4, 0.38 * len(table) + 1.0))
        positions = list(range(len(table)))[::-1]
        rates = pd.to_numeric(table["no_show_rate"], errors="coerce") * 100
        overall = overall_rate * 100
        colours = [theme.series if r > overall else theme.series_muted for r in rates.fillna(0)]
        ax.barh(positions, rates.fillna(0), height=0.66, color=colours)
        ax.set_yticks(positions, table[label_column].tolist())
        ax.tick_params(axis="y", colors=theme.text)
        ax.grid(axis="y", visible=False)
        ax.xaxis.set_major_formatter(PercentFormatter(decimals=0))
        ax.axvline(overall, color=theme.text_secondary, linewidth=1, linestyle="--")
        ax.annotate(
            f"overall {overall_rate:.0%}",
            (overall, 1),
            xycoords=("data", "axes fraction"),
            xytext=(0, 4),
            textcoords="offset points",
            ha="center",
            va="bottom",
            color=theme.text_secondary,
            fontsize=8.5,
        )
        peak = max([*rates.dropna(), overall, 1])
        for y, rate in zip(positions, rates):
            suppressed = pd.isna(rate)
            ax.text(
                (0 if suppressed else rate) + peak * 0.012,
                y,
                "suppressed" if suppressed else f"{rate:.1f}%",
                va="center",
                fontsize=9,
                color=theme.text_secondary if suppressed else theme.text,
                bbox={"facecolor": theme.surface, "edgecolor": "none", "pad": 1.5},
            )
        ax.set_xlim(0, peak * 1.2)
        return ChartRenderer._finish(
            fig, ax, theme, xlabel="No-show rate (share of bookings with attendance recorded)"
        )

    @staticmethod
    def _suppressible_bars(
        table: pd.DataFrame,
        labels: list[str],
        value_column: str,
        value_text,
        xlabel: str,
        theme: Theme,
        *,
        whole_numbers: bool = False,
    ) -> Figure:
        """Horizontal bars, each labelled with its value; "suppressed" text gets no bar."""
        fig, ax = ChartRenderer._figure(theme, height=max(1.6, 0.42 * len(table) + 1.0))
        positions = list(range(len(table)))[::-1]
        values = pd.to_numeric(table[value_column], errors="coerce")
        ax.barh(positions, values.fillna(0), height=0.66, color=theme.series)
        ax.set_yticks(positions, labels)
        ax.tick_params(axis="y", colors=theme.text)
        ax.grid(axis="y", visible=False)
        peak = max([*values.dropna(), 1])
        for y, value in zip(positions, values):
            suppressed = pd.isna(value)
            ax.text(
                (0 if suppressed else value) + peak * 0.012,
                y,
                "suppressed" if suppressed else value_text(value),
                va="center",
                fontsize=9,
                color=theme.text_secondary if suppressed else theme.text,
                bbox={"facecolor": theme.surface, "edgecolor": "none", "pad": 1.5},
            )
        ax.set_xlim(0, peak * 1.2)
        ax.set_ylim(-0.8, len(table) - 0.2)  # keeps a lone bar from filling the chart
        if whole_numbers:
            ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        return ChartRenderer._finish(fig, ax, theme, xlabel=xlabel)

    @staticmethod
    def special_access_students_chart(table: pd.DataFrame, *, dark: bool = False) -> Figure:
        """Students who can book each special department's resources (FR-25)."""
        return ChartRenderer._suppressible_bars(
            table,
            table["department"].tolist(),
            "eligible_students",
            lambda value: f"{value:.0f}",
            "Students who can book",
            ChartRenderer.theme_for(dark),
            whole_numbers=True,
        )

    @staticmethod
    def special_access_chart(table: pd.DataFrame, *, dark: bool = False) -> Figure:
        """Active student bookings per listed student, grouped under department headings (FR-25).

        Departments are ordered by their busiest resource; resources within a
        department by demand.
        """
        theme = ChartRenderer.theme_for(dark)
        data = table.assign(value=pd.to_numeric(table["bookings_per_student"], errors="coerce"))
        order = data.groupby("department")["value"].max().sort_values(ascending=False).index
        rows = []  # top to bottom: (department heading or None, resource name, value)
        for department in order:
            rows.append((department, None, None))
            group = data[data["department"] == department].sort_values("value", ascending=False)
            rows += [(None, name, value) for name, value in zip(group["resource_name"], group["value"])]
        fig, ax = ChartRenderer._figure(theme, height=max(2.4, 0.36 * len(rows) + 1.0))
        positions = list(range(len(rows)))[::-1]
        bar_positions = [y for y, row in zip(positions, rows) if row[0] is None]
        values = [row[2] for row in rows if row[0] is None]
        ax.barh(bar_positions, [0 if pd.isna(v) else v for v in values], height=0.66, color=theme.series)
        ax.set_yticks(bar_positions, [row[1] for row in rows if row[0] is None])
        ax.tick_params(axis="y", colors=theme.text, length=0)
        ax.grid(axis="y", visible=False)
        peak = max([v for v in values if not pd.isna(v)] + [1])
        for y, (heading, _, value) in zip(positions, rows):
            if heading is not None:
                ax.annotate(
                    heading,
                    (0, y),
                    xycoords=("axes fraction", "data"),
                    xytext=(-8, 0),
                    textcoords="offset points",
                    ha="right",
                    va="center",
                    fontsize=9.5,
                    fontweight="bold",
                    color=theme.text,
                    annotation_clip=False,
                )
            else:
                ax.text(
                    (0 if pd.isna(value) else value) + peak * 0.012,
                    y,
                    "–" if pd.isna(value) else f"{value:.1f}",
                    va="center",
                    fontsize=9,
                    color=theme.text,
                    bbox={"facecolor": theme.surface, "edgecolor": "none", "pad": 1.5},
                )
        ax.set_xlim(0, peak * 1.15)
        ax.set_ylim(-0.7, len(rows) - 0.3)
        return ChartRenderer._finish(
            fig, ax, theme, xlabel="Active student bookings per student who can book"
        )
