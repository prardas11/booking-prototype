"""Role-aware dashboard for the Learning-Resource Booking demo."""

from collections import Counter
from datetime import date, datetime

import streamlit as st

import config
from frontend.ui import ROLE_LABELS, Ui
from frontend.viewmodels.analytics_view_model import AnalyticsViewModel
from frontend.viewmodels.auth_view_model import AuthViewModel
from frontend.viewmodels.booking_view_model import BookingViewModel
from models.errors import PermissionDenied, ValidationError
from models.user import User

_ROLE_PERMISSIONS = {
    "Student": [
        "Create bookings for yourself",
        "See, change and cancel your own bookings",
    ],
    "Staff": [
        "Create bookings for yourself or on behalf of a student",
        "See, change and cancel any booking, and record attendance",
        "Delete bookings that have been cancelled",
    ],
    "Manager": [
        "See any booking (read-only)",
        "View analytics: utilisation, busiest times, cancellations, trends",
        "View and export privacy-safe reports as CSV",
    ],
}
_UPCOMING_LIMIT = 6


class HomePage:
    @staticmethod
    def _greeting() -> str:
        hour = datetime.now().hour
        return "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"

    @staticmethod
    def _duration_hours(bookings) -> float:
        minutes = sum(
            BookingViewModel.minutes_from_time(b.end_time)
            - BookingViewModel.minutes_from_time(b.start_time)
            for b in bookings
        )
        return minutes / 60

    @staticmethod
    def _quick_link(key: str, label: str, icon: str) -> None:
        pages = st.session_state["_pages"]
        if key in pages and st.button(
            label,
            key=f"home_quick_{key}",
            icon=icon,
            width="stretch",
            on_click=Ui.clear_booking_navigation_state,
        ):
            st.switch_page(pages[key])

    @staticmethod
    def _render_upcoming(user: User, upcoming) -> None:
        sort_by = Ui.sort_picker("home_upcoming")
        shown = Ui.sort_bookings(upcoming, sort_by)[:_UPCOMING_LIMIT]
        for booking in shown:
            with st.container(border=True):
                tile, details, modify, cancel = st.columns(
                    [0.7, 4, 1.1, 1.1], vertical_alignment="center"
                )
                tile.html(Ui.date_tile(booking.booking_date))
                for_whom = (
                    f" · for {booking.attendee_name}"
                    if booking.booked_for_user_id is not None
                    else ""
                )
                details.markdown(
                    f"**{booking.resource_name}** &nbsp;{Ui.status_badge(booking.status)}  \n"
                    f"{Ui.format_date(booking.booking_date)} · "
                    f"{Ui.format_time(booking.start_time)}–{Ui.format_time(booking.end_time)} · "
                    f"#{booking.booking_id}{for_whom}",
                    unsafe_allow_html=True,
                )
                access = AuthViewModel.booking_access_for(user, booking)
                if access.can_update and modify.button(
                    "Edit",
                    key=f"home_modify_{booking.booking_id}",
                    help="Open this booking to modify it.",
                    icon=":material/edit:",
                    width="stretch",
                ):
                    Ui.navigate_to_booking(
                        booking.booking_id,
                        mode="modify",
                        tab="Active bookings",
                    )
                if access.can_cancel and cancel.button(
                    "Cancel",
                    key=f"home_cancel_{booking.booking_id}",
                    help="Open a confirmation before cancelling.",
                    icon=":material/event_busy:",
                    width="stretch",
                ):
                    Ui.navigate_to_booking(
                        booking.booking_id,
                        mode="view",
                        tab="Active bookings",
                        confirm_cancel=True,
                    )
        if len(upcoming) > _UPCOMING_LIMIT:
            st.caption(
                f"Showing {_UPCOMING_LIMIT} of {len(upcoming)} upcoming bookings. "
                "Open Manage booking to see them all."
            )

    @staticmethod
    def _render_member_home(api, user: User) -> None:
        bookings = BookingViewModel(api)
        upcoming = bookings.home_bookings(user, date.today())
        mine = bookings.my_bookings(user)
        attended = sum(1 for b in mine if b.status == "Attended")
        nxt = min(upcoming, key=lambda b: (b.booking_date, b.start_time), default=None)
        Ui.kpi_cards([
            (
                "Upcoming bookings",
                str(len(upcoming)),
                f"{HomePage._duration_hours(upcoming):g} hours reserved",
            ),
            (
                "Next booking",
                Ui.format_date(nxt.booking_date) if nxt else "—",
                f"{Ui.format_time(nxt.start_time)} · {nxt.resource_name}"
                if nxt
                else "Nothing booked yet",
            ),
            ("Sessions attended", str(attended), "All time"),
            ("Total bookings", str(len(mine)), "Including cancelled"),
        ])

        left, right = st.columns([1.8, 1], gap="large")
        with left:
            Ui.section("Your upcoming bookings")
            if upcoming:
                HomePage._render_upcoming(user, upcoming)
            else:
                st.info(
                    "You have no upcoming bookings. Start one from New booking.",
                    icon=":material/event_available:",
                )
        with right:
            Ui.section("Quick actions")
            with st.container(border=True):
                HomePage._quick_link("create", "Make a new booking", ":material/add_circle:")
                HomePage._quick_link("search", "Find bookings", ":material/search:")
                HomePage._quick_link("manage", "Manage my bookings", ":material/edit_calendar:")
            Ui.section("What you can do")
            with st.container(border=True):
                st.markdown("\n".join(f"- {p}" for p in _ROLE_PERMISSIONS[user.role]))

    @staticmethod
    def _render_manager_home(api, user: User) -> None:
        period = Ui.default_period(api)
        snap = AnalyticsViewModel(api).snapshot(user, period)
        st.caption(
            f":material/date_range: Snapshot for {Ui.format_date(period.start)} – "
            f"{Ui.format_date(period.end)}"
        )
        Ui.kpi_cards([
            ("Total bookings", f"{snap.total_bookings:,}", f"{snap.active_bookings:,} active"),
            ("Average utilisation", Ui.percent(snap.mean_utilisation), "Across all resources"),
            (
                "Cancellation rate",
                Ui.percent(snap.cancellation_rate),
                f"{snap.cancelled_bookings:,} cancelled",
            ),
            (
                "Underused resources",
                f"{snap.underused_resources} of {snap.resource_count}",
                f"Below {AnalyticsViewModel.underused_threshold():.0%} utilisation",
            ),
            (
                "Pressure weeks",
                str(snap.pressure_weeks),
                f"Above {AnalyticsViewModel.pressure_multiplier()}× median demand",
            ),
        ])
        left, right = st.columns([1.8, 1], gap="large")
        with left:
            Ui.section("Most booked resources")
            top = snap.top_resources
            if top.empty:
                st.info("No bookings in this period.", icon=":material/info:")
            else:
                st.dataframe(
                    top,
                    hide_index=True,
                    width="stretch",
                    column_config={
                        "resource_name": "Resource",
                        "resource_type": "Type",
                        "active_bookings": st.column_config.ProgressColumn(
                            "Active bookings",
                            format="%d",
                            min_value=0,
                            max_value=int(top["active_bookings"].max()),
                        ),
                    },
                )
        with right:
            Ui.section("Quick actions")
            with st.container(border=True):
                HomePage._quick_link("analytics", "Open analytics", ":material/insights:")
                HomePage._quick_link("reports", "Download reports", ":material/download:")
                HomePage._quick_link("search", "Look up a booking", ":material/search:")

    @staticmethod
    def _render_catalogue(api, user: User) -> None:
        resources = BookingViewModel(api).bookable_resources(user, active_only=True)
        counts = Counter(r.resource_type for r in resources)
        seats = Counter()
        for r in resources:
            seats[r.resource_type] += r.capacity
        Ui.section("Bookable resources")
        Ui.kpi_cards(
            [(kind, str(n), f"{seats[kind]} places in total") for kind, n in sorted(counts.items())]
        )

    @staticmethod
    def _reply_to_retention(api, user: User, notice_id: int, choice: str) -> None:
        try:
            api.reply_to_retention_notice(user, notice_id, choice)
        except (PermissionDenied, ValidationError) as error:
            Ui.show_error(error)
            return
        Ui.flash("Your reply has been recorded.")
        st.rerun()

    @staticmethod
    def _render_retention_notice(api, user: User) -> None:
        notice = api.retention_notice_for(user)
        if notice is None:
            return
        with st.container(border=True):
            Ui.section("Old booking data is due for deletion")
            st.markdown(
                f"**{notice.booking_count}** of your bookings dated on or before "
                f"{Ui.format_date(notice.cutoff_date)} are more than "
                f"{config.RETENTION_MONTHS} months old. Unless you opt out by "
                f"**{Ui.format_date(notice.reply_by)}**, they will be deleted. If you opt out, "
                "they are kept for planning with your name, ID and reason removed."
            )
            if notice.response:
                st.caption(
                    f"Your reply: {notice.response}. You can change it until the notice "
                    "is processed."
                )
            agree, opt_out = st.columns(2)
            if agree.button("Agree to deletion", key="retention_agree", width="stretch"):
                HomePage._reply_to_retention(api, user, notice.notice_id, "Agree")
            if opt_out.button(
                "Opt out: keep my bookings, masked", key="retention_opt_out", width="stretch"
            ):
                HomePage._reply_to_retention(api, user, notice.notice_id, "Opt out")

    @staticmethod
    def render(api, user: User) -> None:
        Ui.show_flash()
        Ui.hero(
            f"{HomePage._greeting()}, {user.display_name}",
            f"{ROLE_LABELS[user.role]} · {user.department}. "
            + (
                "Here is what is happening across learning resources."
                if user.role == "Manager"
                else "Here is what you have coming up."
            ),
            chip=date.today().strftime("%A %d %B %Y"),
        )
        HomePage._render_retention_notice(api, user)
        if user.role == "Manager":
            HomePage._render_manager_home(api, user)
        else:
            HomePage._render_member_home(api, user)
        HomePage._render_catalogue(api, user)
