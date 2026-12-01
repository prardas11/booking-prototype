"""Reports page: summary tables and CSV exports for the Learning Resources Manager."""

import io
import zipfile

import streamlit as st

from booking_app import auth, config, ui
from booking_app.models import User
from booking_app.services import analytics_service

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


def render_reports_page(connection, user: User) -> None:
    ui.page_header(
        "Reports",
        "View and download privacy-safe summaries for the selected period.",
        icon="📄",
    )
    if not auth.can_export(user):
        st.error("Reports are available to the Learning Resources Manager only.", icon="🚫")
        return

    period = ui.period_picker(connection, "reports")
    if period is None:
        return
    report = analytics_service.build_report(connection, user, period)
    tables = analytics_service.export_tables(report, user)
    stamp = f"{period.start:%Y%m%d}-{period.end:%Y%m%d}"

    st.caption(
        f"{ui.format_date(period.start)} – {ui.format_date(period.end)}. "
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
            display_table["week_start"] = display_table["week_start"].map(ui.format_date)
        if "time" in display_table:
            display_table["time"] = display_table["time"].map(ui.format_time)
        st.dataframe(display_table, hide_index=True, width="stretch")
        st.download_button(
            f"⬇️ Download {_TITLES[name].lower()} (CSV)",
            table.to_csv(index=False).encode("utf-8"),
            file_name=f"{name}_{stamp}.csv",
            mime="text/csv",
            key=f"dl_{name}",
        )
