"""Analytics page for the Learning Resources Manager."""

import matplotlib.pyplot as plt
import streamlit as st

import config
from frontend.ui import Ui
from frontend.chart_renderer import ChartRenderer
from frontend.viewmodels.auth_view_model import AuthViewModel
from models.user import User


class AnalyticsPage:
    @staticmethod
    def _chart(fig) -> None:
        st.pyplot(fig, width="stretch")
        plt.close(fig)

    @staticmethod
    def _card(title: str, caption: str = ""):
        """A bordered panel with a heading; use as a context manager."""
        box = st.container(border=True)
        box.markdown(f"**{title}**")
        if caption:
            box.caption(caption)
        return box

    @staticmethod
    def render(api, user: User) -> None:
        Ui.page_header(
            "Analytics",
            "Explore resource use, demand patterns, cancellations, and trends.",
            icon="📊",
            eyebrow="Learning Resources Manager",
        )
        if not AuthViewModel.access_for(user).can_view_analytics:
            st.error(
                "Analytics are available to the Learning Resources Manager only.",
                icon=":material/block:",
            )
            return

        pick, note = st.columns([1, 2], vertical_alignment="bottom")
        with pick:
            period = Ui.period_picker(api, "analytics")
        if period is None:
            return
        report = api.analytics_report(user, period)
        dark = Ui.is_dark()
        s = report.summary
        note.caption(
            f":material/date_range: {Ui.format_date(period.start)} – {Ui.format_date(period.end)} "
            f"({period.days} days). "
            "Active = Booked, Attended or No-show. No individual IDs are shown."
        )
        if s["total_bookings"] == 0:
            st.info(
                "There are no bookings in this period. Choose another period above.",
                icon=":material/info:",
            )
            return

        util = report.utilisation
        underused = int(util["underused"].sum())
        weeks = report.pressure_weeks
        pressure_count = int(weeks["pressure_week"].sum()) if not weeks.empty else 0
        Ui.kpi_cards([
            ("Total bookings", f"{s['total_bookings']:,}", f"{s['active_bookings']:,} active"),
            (
                "Average utilisation",
                Ui.percent(float(util["utilisation"].mean())),
                "Across all resources",
            ),
            (
                "Cancellation rate",
                Ui.percent(s["cancellation_rate"]),
                f"{s['cancelled_bookings']:,} cancelled",
            ),
            (
                "Underused",
                f"{underused} of {len(util)}",
                f"Below {config.UNDERUSED_THRESHOLD:.0%} utilisation",
            ),
            (
                "Pressure weeks",
                str(pressure_count),
                f"Above {config.PRESSURE_WEEK_MULTIPLIER}× median",
            ),
        ])

        overview, timing, trends, demand = st.tabs([
            ":material/bar_chart: Utilisation",
            ":material/schedule: Peak times",
            ":material/trending_up: Trends & cancellations",
            ":material/groups: Demand by group",
        ])

        with overview:
            with AnalyticsPage._card(
                "Resource utilisation",
                "Booked time as a share of each resource's opening minutes. "
                "Shared session places count once.",
            ):
                AnalyticsPage._chart(
                    ChartRenderer.utilisation_chart(util, config.UNDERUSED_THRESHOLD, dark=dark)
                )
                with st.expander("Show table"):
                    st.dataframe(
                        util.assign(
                            utilisation=lambda t: t["utilisation"].map(Ui.percent),
                            underused=lambda t: t["underused"].map({True: "▼ Yes", False: "No"}),
                        ),
                        hide_index=True,
                        width="stretch",
                    )
            freq = report.resource_frequency
            with AnalyticsPage._card("Most booked resources"):
                AnalyticsPage._chart(
                    ChartRenderer.horizontal_bars(
                        freq["resource_name"].tolist(),
                        freq["active_bookings"].tolist(),
                        dark=dark,
                        xlabel="Active bookings",
                    )
                )
                with st.expander("Show table"):
                    st.dataframe(freq, hide_index=True, width="stretch")

        with timing:
            left, right = st.columns(2)
            with left, AnalyticsPage._card("By weekday"):
                AnalyticsPage._chart(
                    ChartRenderer.vertical_bars(
                        [d[:3] for d in report.busiest_days["weekday"]],
                        report.busiest_days["active_bookings"].tolist(),
                        dark=dark,
                        ylabel="Active bookings",
                    )
                )
            with right, AnalyticsPage._card("By start time"):
                busiest_hours = report.busiest_hours.copy()
                busiest_hours["time"] = busiest_hours["time"].map(Ui.format_time)
                AnalyticsPage._chart(
                    ChartRenderer.vertical_bars(
                        busiest_hours["time"].tolist(),
                        busiest_hours["active_bookings"].tolist(),
                        dark=dark,
                        ylabel="Active bookings",
                    )
                )
            day_hour_matrix = report.day_hour_matrix.copy()
            day_hour_matrix.columns = [Ui.format_time(value) for value in day_hour_matrix.columns]
            with AnalyticsPage._card("Weekday × start time", "Darker cells mean more active bookings."):
                AnalyticsPage._chart(ChartRenderer.heatmap(day_hour_matrix, dark=dark))
                with st.expander("Show table"):
                    st.dataframe(day_hour_matrix, width="stretch")

        with trends:
            with AnalyticsPage._card(
                "Weekly trend and pressure weeks",
                f"A pressure week has more than {config.PRESSURE_WEEK_MULTIPLIER} × the median "
                f"weekly active bookings. {pressure_count} pressure week(s) in this period.",
            ):
                AnalyticsPage._chart(ChartRenderer.trend_chart(weeks, dark=dark))
                with st.expander("Show table"):
                    st.dataframe(
                        weeks.assign(
                            week_start=weeks["week_start"].dt.strftime("%d/%b/%Y"),
                            pressure_week=weeks["pressure_week"].map({True: "▲ Yes", False: "No"}),
                        ),
                        hide_index=True,
                        width="stretch",
                    )
            with AnalyticsPage._card("Cancellations by resource type"):
                st.dataframe(
                    report.cancellations,
                    hide_index=True,
                    width="stretch",
                    column_config={
                        "cancellation_rate": st.column_config.ProgressColumn(
                            "Cancellation rate", format="percent", min_value=0.0, max_value=1.0,
                        ),
                    },
                )

        with demand:
            st.caption(
                f":material/shield: Groups with fewer than {config.SUPPRESSION_THRESHOLD} bookings "
                f"show “{config.SUPPRESSED_LABEL}” to protect privacy."
            )
            with AnalyticsPage._card(
                "No-show rate by group",
                "Past student bookings only. Rate = no-shows ÷ bookings with attendance "
                f"recorded (overall {Ui.percent(report.no_show_overall)}); bookings never marked "
                "attended or no-show are listed as “not recorded”. Darker bars are above the "
                "overall rate. No individuals are shown.",
            ):
                groupings = {
                    "Resource type": "resource_type", "Department": "department", "Course": "course",
                }
                chosen = groupings[
                    st.radio("Group by", list(groupings), horizontal=True, key="no_show_group")
                ]
                rates = report.no_show_rates[chosen]
                AnalyticsPage._chart(
                    ChartRenderer.no_show_chart(
                        rates, chosen, overall_rate=report.no_show_overall, dark=dark
                    )
                )
                with st.expander("Show table"):
                    st.dataframe(
                        rates.assign(
                            no_show_rate=rates["no_show_rate"].map(
                                lambda r: Ui.percent(r) if isinstance(r, float) else r
                            )
                        ).astype(str),
                        hide_index=True,
                        width="stretch",
                    )
            special = report.special_access
            if special.empty:
                with AnalyticsPage._card("Special-access resources"):
                    st.info(
                        "No department has a special-access list yet.", icon=":material/info:"
                    )
            else:
                left, right = st.columns(2)
                with left, AnalyticsPage._card(
                    "Students who can book special-access resources",
                    "Only students on a department's list can book its special resources. "
                    "Counts only; no individuals are shown.",
                ):
                    students = report.special_access_students
                    AnalyticsPage._chart(
                        ChartRenderer.special_access_students_chart(students, dark=dark)
                    )
                    with st.expander("Show table"):
                        st.dataframe(students, hide_index=True, width="stretch")
                with right, AnalyticsPage._card(
                    "Demand for special-access resources",
                    "Active student bookings in this period per student who can book. "
                    "No individuals are shown.",
                ):
                    AnalyticsPage._chart(ChartRenderer.special_access_chart(special, dark=dark))
                    with st.expander("Show table"):
                        st.dataframe(
                            special.assign(
                                bookings_per_student=special["bookings_per_student"].round(1)
                            ),
                            hide_index=True,
                            width="stretch",
                        )
            left, right = st.columns(2)
            with left, AnalyticsPage._card("By department"):
                st.dataframe(report.departments, hide_index=True, width="stretch")
            with right, AnalyticsPage._card("By course"):
                st.dataframe(report.courses, hide_index=True, width="stretch")
