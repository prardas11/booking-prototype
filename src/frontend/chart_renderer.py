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


@dataclass(frozen=True)
class Theme:
    series: str
    series_2: str
    status_serious: str
    text: str
    text_secondary: str
    grid: str
    sequential: tuple[str, ...]


LIGHT = Theme(
    series="#684278",
    series_2="#D19A00",
    status_serious="#dc3c3d",
    text="#2B2630",
    text_secondary="#665E6B",
    grid="#E7E1EA",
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
    series_2="#E8BE55",
    status_serious="#eb6263",
    text="#efefef",
    text_secondary="#9c9c9c",
    grid="#303030",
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
        ax.tick_params(colors=theme.text_secondary, labelsize=8.5, length=0)
        ax.grid(color=theme.grid, linewidth=0.8)
        ax.set_axisbelow(True)
        return fig, ax

    @staticmethod
    def _finish(fig: Figure, ax, theme: Theme, xlabel: str = "", ylabel: str = "") -> Figure:
        if xlabel:
            ax.set_xlabel(xlabel, color=theme.text_secondary, fontsize=9)
        if ylabel:
            ax.set_ylabel(ylabel, color=theme.text_secondary, fontsize=9)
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
        ax.grid(axis="y", visible=False)
        peak = max(values, default=0)
        for y, value in zip(positions, values):
            ax.text(
                value + peak * 0.01,
                y,
                f"{value:,.0f}",
                va="center",
                color=theme.text_secondary,
                fontsize=8,
            )
        ax.set_xlim(0, peak * 1.1 if peak else 1)
        return ChartRenderer._finish(fig, ax, theme, xlabel=xlabel)

    @staticmethod
    def vertical_bars(
        labels: list[str], values: list[float], *, dark: bool = False, ylabel: str = ""
    ) -> Figure:
        theme = ChartRenderer.theme_for(dark)
        fig, ax = ChartRenderer._figure(theme, height=3.0)
        bars = ax.bar(labels, values, width=0.66, color=theme.series)
        ax.bar_label(
            bars,
            labels=[f"{v:,.0f}" for v in values],
            padding=2,
            color=theme.text_secondary,
            fontsize=8,
        )
        ax.grid(axis="x", visible=False)
        if len(labels) > 8:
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
        ax.grid(axis="y", visible=False)
        ax.axvline(threshold * 100, color=theme.text_secondary, linewidth=1, linestyle="--")
        ax.text(
            threshold * 100,
            len(table) - 0.35,
            f" {threshold:.0%} threshold",
            color=theme.text_secondary,
            fontsize=8,
            va="bottom",
        )
        peak = max(rates + [threshold * 100])
        for y, rate, under in zip(positions, rates, table["underused"]):
            label = f"{rate:.1f}%" + ("  ▼ underused" if under else "")
            ax.text(
                rate + peak * 0.01,
                y,
                label,
                va="center",
                fontsize=8,
                color=theme.text if under else theme.text_secondary,
            )
        ax.set_xlim(0, peak * 1.35)
        return ChartRenderer._finish(fig, ax, theme, xlabel="Utilisation (% of opening minutes)")

    @staticmethod
    def trend_chart(weekly: pd.DataFrame, *, dark: bool = False) -> Figure:
        """Weekly active bookings with pressure weeks marked and labelled."""
        theme = ChartRenderer.theme_for(dark)
        fig, ax = ChartRenderer._figure(theme, height=3.2)
        if weekly.empty:
            return ChartRenderer._finish(fig, ax, theme)
        x = weekly["week_start"]
        ax.plot(
            x,
            weekly["active_bookings"],
            color=theme.series,
            linewidth=2,
            marker="o",
            markersize=4,
            label="Active bookings",
        )
        ax.xaxis.set_major_formatter(DateFormatter("%d/%b/%Y"))
        ax.axhline(
            weekly["pressure_limit"].iloc[0],
            color=theme.text_secondary,
            linewidth=1,
            linestyle="--",
        )
        ax.text(
            x.iloc[0],
            weekly["pressure_limit"].iloc[0],
            " pressure limit (1.5 × median)",
            color=theme.text_secondary,
            fontsize=8,
            va="bottom",
        )
        pressure = weekly[weekly["pressure_week"]]
        if not pressure.empty:
            ax.scatter(
                pressure["week_start"],
                pressure["active_bookings"],
                s=70,
                color=theme.status_serious,
                zorder=3,
                edgecolors="none",
            )
            for _, row in pressure.iterrows():
                ax.annotate(
                    "▲ pressure",
                    (row["week_start"], row["active_bookings"]),
                    textcoords="offset points",
                    xytext=(0, 8),
                    ha="center",
                    fontsize=8,
                    color=theme.text,
                )
        ax.set_ylim(0, max(weekly["active_bookings"].max(), weekly["pressure_limit"].iloc[0]) * 1.2)
        ax.grid(axis="x", visible=False)
        fig.autofmt_xdate(rotation=30, ha="right")
        return ChartRenderer._finish(fig, ax, theme, ylabel="Active bookings per week")

    @staticmethod
    def heatmap(matrix: pd.DataFrame, *, dark: bool = False) -> Figure:
        """Weekday x start-hour heatmap on a single-hue sequential ramp."""
        theme = ChartRenderer.theme_for(dark)
        fig, ax = ChartRenderer._figure(theme, height=3.0)
        ax.grid(False)
        ax.spines["bottom"].set_visible(False)
        cmap = LinearSegmentedColormap.from_list("seq", theme.sequential)
        image = ax.imshow(matrix.values, cmap=cmap, aspect="auto")
        # Write each count in its cell so the heatmap can be read without colour,
        # in dark text on light cells and light text on dark cells.
        for row, col in np.ndindex(matrix.shape):
            value = matrix.values[row, col]
            red, green, blue, _ = image.cmap(image.norm(value))
            light_cell = 0.2126 * red + 0.7152 * green + 0.0722 * blue > 0.5
            ax.text(
                col,
                row,
                f"{value:,.0f}",
                ha="center",
                va="center",
                fontsize=7,
                color="#191919" if light_cell else "#ffffff",
            )
        ax.set_xticks(range(len(matrix.columns)), matrix.columns, rotation=45)
        ax.set_yticks(range(len(matrix.index)), [d[:3] for d in matrix.index])
        bar = fig.colorbar(image, ax=ax, fraction=0.03, pad=0.02)
        bar.outline.set_visible(False)
        bar.ax.tick_params(colors=theme.text_secondary, labelsize=8, length=0)
        bar.set_label("Active bookings", color=theme.text_secondary, fontsize=8)
        return ChartRenderer._finish(fig, ax, theme)
