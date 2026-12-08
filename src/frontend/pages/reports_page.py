"""Reports page: summary tables and CSV exports for the Learning Resources Manager."""

import io
import zipfile

import streamlit as st

import config
from frontend.ui import Ui
from frontend.viewmodels.auth_view_model import AuthViewModel
from models.user import User

_TITLES = {
    "resource_utilisation": "Resource utilisation",
    "resource_frequency": "Bookings per resource",
    "cancellations": "Cancellations",
    "weekly_demand": "Weekly demand and pressure weeks",
    "busiest_days": "Busiest days",
    "busiest_times": "Busiest start times",
    "department_demand": "Demand by department",
    "course_demand": "Demand by course",
    "no_show_rates": "No-show rate by group",
    "special_access_demand": "Special-access resource demand",
}
_ICONS = {
    "resource_utilisation": ":material/bar_chart:",
    "resource_frequency": ":material/leaderboard:",
    "cancellations": ":material/event_busy:",
    "weekly_demand": ":material/trending_up:",
    "busiest_days": ":material/calendar_month:",
    "busiest_times": ":material/schedule:",
    "department_demand": ":material/apartment:",
    "course_demand": ":material/school:",
    "no_show_rates": ":material/person_off:",
    "special_access_demand": ":material/lock:",
}


class ReportsPage:
    @staticmethod
    def render(api, user: User) -> None:
        Ui.page_header(
            "Reports",
            "View and download privacy-safe summaries for the selected period.",
            icon="📄",
            eyebrow="Learning Resources Manager",
        )
        if not AuthViewModel.access_for(user).can_export:
            st.error(
                "Reports are available to the Learning Resources Manager only.",
                icon=":material/block:",
            )
            return

        pick, _ = st.columns([1, 2])
        with pick:
            period = Ui.period_picker(api, "reports")
        if period is None:
            return
        report = api.analytics_report(user, period)
        tables = api.export_tables(report, user)
        stamp = f"{period.start:%Y%m%d}-{period.end:%Y%m%d}"

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, table in tables.items():
                archive.writestr(f"{name}_{stamp}.csv", table.to_csv(index=False))

        with st.container(border=True):
            text, action = st.columns([2, 1], vertical_alignment="center")
            text.markdown(
                f"**Full report pack** · {len(tables)} tables · "
                f"{Ui.format_date(period.start)} – {Ui.format_date(period.end)}"
            )
            text.caption(
                ":material/shield: Exports contain no student or staff IDs or names; groups "
                f"under {config.SUPPRESSION_THRESHOLD} bookings show “{config.SUPPRESSED_LABEL}”."
            )
            action.download_button(
                "Download all (ZIP)",
                buffer.getvalue(),
                file_name=f"booking_reports_{stamp}.zip",
                mime="application/zip",
                type="primary",
                icon=":material/download:",
                width="stretch",
            )

        for name, table in tables.items():
            with st.container(border=True):
                head, button = st.columns([3, 1], vertical_alignment="center")
                head.markdown(f"{_ICONS[name]} **{_TITLES[name]}**")
                if table.empty:
                    Ui.note("No data for this period.", icon=":material/info:")
                    continue
                button.download_button(
                    "CSV",
                    table.to_csv(index=False).encode("utf-8"),
                    file_name=f"{name}_{stamp}.csv",
                    mime="text/csv",
                    key=f"dl_{name}",
                    icon=":material/download:",
                    width="stretch",
                )
                display_table = table.copy()
                if "week_start" in display_table:
                    display_table["week_start"] = display_table["week_start"].map(Ui.format_date)
                if "time" in display_table:
                    display_table["time"] = display_table["time"].map(Ui.format_time)
                st.dataframe(display_table, hide_index=True, width="stretch")
