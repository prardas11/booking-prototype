"""Retention page: read-only counts of the 12-month review for the Learning Resources Manager."""

import streamlit as st

import config
from frontend.ui import Ui
from frontend.viewmodels.auth_view_model import AuthViewModel
from models.user import User


class RetentionPage:
    @staticmethod
    def render(api, user: User) -> None:
        Ui.page_header(
            "Data retention",
            f"Bookings are reviewed {config.RETENTION_MONTHS} months after their date. "
            "Counts only: no person is shown.",
            icon="🗂️",
            eyebrow="Learning Resources Manager",
        )
        if not AuthViewModel.access_for(user).can_view_retention:
            st.error(
                "The retention status is available to the Learning Resources Manager only.",
                icon=":material/block:",
            )
            return

        status = api.retention_status(user)
        st.caption(
            f"Bookings dated on or before {Ui.format_date(status.cutoff_date)} are due for review."
        )

        Ui.section("Waiting")
        Ui.kpi_cards([
            (
                "Due, not yet notified",
                str(status.due_people_without_notice),
                "People who get a notice on the next run",
            ),
            (
                "Notices open",
                str(status.open_notices),
                f"{status.awaiting_reply} awaiting a reply",
            ),
            (
                "Next reply deadline",
                Ui.format_date(status.next_reply_deadline) if status.next_reply_deadline else "—",
                f"Unanswered notices default to deletion after {config.RETENTION_REPLY_DAYS} days",
            ),
            (
                "Ready to process",
                str(status.ready_to_process),
                "Answered or expired; applied on the next run",
            ),
        ])

        Ui.section("Replies so far")
        Ui.kpi_cards([
            ("Agreed to deletion", str(status.replied_agree), "Open notices"),
            ("Opted out", str(status.replied_opt_out), "Open notices, to be masked"),
            ("No reply yet", str(status.awaiting_reply), "Open notices"),
        ])

        Ui.section("Settled")
        Ui.kpi_cards([
            (
                "Bookings deleted",
                f"{status.bookings_deleted:,}",
                f"{status.notices_deleted} notice(s)",
            ),
            (
                "Bookings masked",
                f"{status.bookings_masked:,}",
                f"{status.notices_masked} notice(s)",
            ),
            ("Masked accounts", f"{status.masked_accounts:,}", "Placeholders, not real people"),
            (
                "Last run that settled notices",
                Ui.format_date(status.last_processed_on) if status.last_processed_on else "—",
                "",
            ),
        ])
        st.info(
            "This page is read-only. A retention run is started by an administrator with "
            "`python -m features.retention.retention_service`, because it deletes data.",
            icon=":material/info:",
        )
