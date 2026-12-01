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
}
_ICONS = {
    "resource_utilisation": "📈",
    "resource_frequency": "🏆",
    "cancellations": "↩️",
    "weekly_demand": "📆",
    "busiest_days": "📅",
    "busiest_times": "🕒",
    "department_demand": "🏢",
    "course_demand": "📚",
}


class ReportsPage:
    @staticmethod
    def render(api, user: User) -> None:
        Ui.page_header(
            "Reports",
            "View and download privacy-safe summaries for the selected period.",
            icon="📄",
        )
        if not AuthViewModel.access_for(user).can_export:
            st.error("Reports are available to the Learning Resources Manager only.", icon="🚫")
            return

        period = Ui.period_picker(api, "reports")
        if period is None:
            return
        report = api.analytics_report(user, period)
        tables = api.export_tables(report, user)
        stamp = f"{period.start:%Y%m%d}-{period.end:%Y%m%d}"

        st.caption(
            f"{Ui.format_date(period.start)} – {Ui.format_date(period.end)}. "
            "Exports contain no student or "
            f"staff IDs or names; groups under {config.SUPPRESSION_THRESHOLD} bookings show "
            f"“{config.SUPPRESSED_LABEL}”."
        )

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, table in tables.items():
                archive.writestr(f"{name}_{stamp}.csv", table.to_csv(index=False))
        with st.container(border=True):
            st.subheader("📦 Export reports")
            st.download_button(
                "📦 Download all reports (ZIP of CSV files)",
                buffer.getvalue(),
                file_name=f"booking_reports_{stamp}.zip",
                mime="application/zip",
                type="primary",
            )

        for name, table in tables.items():
            st.subheader(f"{_ICONS[name]} {_TITLES[name]}")
            if table.empty:
                st.info("No data for this period.")
                continue
            display_table = table.copy()
            if "week_start" in display_table:
                display_table["week_start"] = display_table["week_start"].map(Ui.format_date)
            if "time" in display_table:
                display_table["time"] = display_table["time"].map(Ui.format_time)
            st.dataframe(display_table, hide_index=True, width="stretch")
            st.download_button(
                f"⬇️ Download {_TITLES[name].lower()} (CSV)",
                table.to_csv(index=False).encode("utf-8"),
                file_name=f"{name}_{stamp}.csv",
                mime="text/csv",
                key=f"dl_{name}",
            )
