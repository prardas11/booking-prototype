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
    def render(api, user: User) -> None:
        Ui.page_header(
            "Analytics",
            "Explore resource use, demand patterns, cancellations, and trends.",
            icon="📊",
        )
        if not AuthViewModel.access_for(user).can_view_analytics:
            st.error("Analytics are available to the Learning Resources Manager only.", icon="🚫")
            return

        period = Ui.period_picker(api, "analytics")
        if period is None:
            return
        report = api.analytics_report(user, period)
        dark = Ui.is_dark()
        s = report.summary
        st.caption(
            f"{Ui.format_date(period.start)} – {Ui.format_date(period.end)} "
            f"({period.days} days). "
            "Active = Booked, Attended or No-show. No individual IDs are shown."
        )
        if s["total_bookings"] == 0:
            st.info("There are no bookings in this period. Choose another period above.")
            return

        underused = int(report.utilisation["underused"].sum())
        with st.container(border=True):
            st.subheader("📈 At a glance")
            cols = st.columns(5)
            cols[0].metric("Total bookings", f"{s['total_bookings']:,}")
            cols[1].metric("Active bookings", f"{s['active_bookings']:,}")
            cols[2].metric("Cancelled", f"{s['cancelled_bookings']:,}")
            cols[3].metric("Cancellation rate", Ui.percent(s["cancellation_rate"]))
            cols[4].metric(
                f"Underused (<{config.UNDERUSED_THRESHOLD:.0%})",
                f"{underused} of {len(report.utilisation)}",
            )

        st.subheader("📈 Resource utilisation")
        st.caption(
            "Booked time as a share of each resource's opening minutes. Shared session places count once."
        )
        AnalyticsPage._chart(
            ChartRenderer.utilisation_chart(
                report.utilisation, config.UNDERUSED_THRESHOLD, dark=dark
            )
        )
        with st.expander("📋 Utilisation table"):
            table = report.utilisation.assign(
                utilisation=lambda t: t["utilisation"].map(Ui.percent),
                underused=lambda t: t["underused"].map({True: "▼ Yes", False: "No"}),
            )
            st.dataframe(table, hide_index=True, width="stretch")

        st.subheader("🏆 Most booked resources")
        freq = report.resource_frequency
        AnalyticsPage._chart(
            ChartRenderer.horizontal_bars(
                freq["resource_name"].tolist(),
                freq["active_bookings"].tolist(),
                dark=dark,
                xlabel="Active bookings",
            )
        )
        with st.expander("📋 Resource frequency table"):
            st.dataframe(freq, hide_index=True, width="stretch")

        st.subheader("🕒 Busiest days and times")
        left, right = st.columns(2)
        with left:
            st.markdown("**📅 By weekday**")
            AnalyticsPage._chart(
                ChartRenderer.vertical_bars(
                    [d[:3] for d in report.busiest_days["weekday"]],
                    report.busiest_days["active_bookings"].tolist(),
                    dark=dark,
                    ylabel="Active bookings",
                )
            )
        with right:
            st.markdown("**🕒 By start time**")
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
        st.markdown("**Weekday × start time**")
        day_hour_matrix = report.day_hour_matrix.copy()
        day_hour_matrix.columns = [Ui.format_time(value) for value in day_hour_matrix.columns]
        AnalyticsPage._chart(ChartRenderer.heatmap(day_hour_matrix, dark=dark))
        with st.expander("📋 Day and time table"):
            st.dataframe(day_hour_matrix, width="stretch")

        st.subheader("📆 Weekly trend and pressure weeks")
        weeks = report.pressure_weeks
        pressure_count = int(weeks["pressure_week"].sum()) if not weeks.empty else 0
        st.caption(
            f"A pressure week has more than {config.PRESSURE_WEEK_MULTIPLIER} × the median weekly "
            f"active bookings. {pressure_count} pressure week(s) in this period."
        )
        AnalyticsPage._chart(ChartRenderer.trend_chart(weeks, dark=dark))
        with st.expander("📋 Weekly table"):
            st.dataframe(
                weeks.assign(
                    week_start=weeks["week_start"].dt.strftime("%d/%b/%Y"),
                    pressure_week=weeks["pressure_week"].map({True: "▲ Yes", False: "No"}),
                ),
                hide_index=True,
                width="stretch",
            )

        st.subheader("↩️ Cancellations")
        st.dataframe(
            report.cancellations.assign(
                cancellation_rate=report.cancellations["cancellation_rate"].map(Ui.percent)
            ),
            hide_index=True,
            width="stretch",
        )

        st.subheader("🏷️ Demand by department and course")
        st.caption(
            f"Groups with fewer than {config.SUPPRESSION_THRESHOLD} bookings show "
            f"“{config.SUPPRESSED_LABEL}” to protect privacy."
        )
        left, right = st.columns(2)
        left.dataframe(report.departments, hide_index=True, width="stretch")
        right.dataframe(report.courses, hide_index=True, width="stretch")
