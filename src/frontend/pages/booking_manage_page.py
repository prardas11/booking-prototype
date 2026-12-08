"""Role-aware booking history, details, and management actions."""

from datetime import date

import streamlit as st

from frontend.ui import Ui
from models.booking import Booking
from models.booking_requests import BookingFilters, BookingUpdate
from models.user import User
from frontend.pages.sessions_page import SessionsPage
from frontend.viewmodels.auth_view_model import AuthViewModel
from frontend.viewmodels.booking_view_model import BookingViewModel

_TAB_LABELS = {
    "active": "Active bookings",
    "cancelled": "Cancelled bookings",
    "past": "Past bookings",
}


class BookingManagePage:
    @staticmethod
    def _resource_label(resource) -> str:
        return f"{resource.name} · {resource.resource_type} · seats {resource.capacity}"

    @staticmethod
    def _time_inputs(
        prefix: str, start_default: str = "09:00", end_default: str = "10:00"
    ) -> tuple[str, str]:
        times = BookingViewModel.booking_times()
        col1, col2 = st.columns(2)
        start = col1.selectbox(
            "Start time *",
            times[:-1],
            index=times.index(start_default) if start_default in times[:-1] else 0,
            key=f"{prefix}_start",
            format_func=Ui.format_time,
        )
        end = col2.selectbox(
            "End time *",
            times[1:],
            index=times[1:].index(end_default) if end_default in times[1:] else 0,
            key=f"{prefix}_end",
            format_func=Ui.format_time,
        )
        return start, end

    @staticmethod
    def _render_details(booking: Booking, unavailable_message: str | None = None) -> None:
        with st.container(border=True):
            col1, col2, col3 = st.columns(3)
            col1.markdown(f"**Booking #{booking.booking_id}**  \n{booking.status}")
            if unavailable_message:
                col1.html(Ui.unavailable_badge())
            col1.html(Ui.booking_code_badge(booking.booking_code))
            col2.markdown(
                f"**{booking.resource_name}**  \n"
                f"{Ui.format_date(booking.booking_date)}, "
                f"{Ui.format_time(booking.start_time)}–{Ui.format_time(booking.end_time)}"
            )
            col3.markdown(
                f"**For** {booking.attendee_name} ({booking.attendee_id})  \n"
                f"Booked by {booking.booked_by_name}"
            )
            st.caption(
                f"Created on {Ui.format_date(booking.created_at)} · "
                f"{booking.department} · {booking.course or 'No course'}"
            )
            st.markdown(
                ("Session place · " if booking.slot_id else "")
                + ("Course booking · " if booking.course_booking else "")
                + f"Reason: {booking.reason or '—'}"
            )

    @staticmethod
    def _render_edit(api, user: User, booking: Booking) -> None:
        today = date.today()
        resources = BookingViewModel(api).resources(active_only=True)
        reschedulable = booking.status == "Booked" and booking.slot_id is None
        with st.container(border=True):
            with st.form(f"edit_{booking.booking_id}"):
                st.subheader("Edit booking")
                if reschedulable:
                    resource_ids = [resource.resource_id for resource in resources]
                    resource = st.selectbox(
                        "Resource *",
                        resources,
                        format_func=BookingManagePage._resource_label,
                        index=(
                            resource_ids.index(booking.resource_id)
                            if booking.resource_id in resource_ids
                            else 0
                        ),
                    )
                    current = date.fromisoformat(booking.booking_date)
                    booking_date = st.date_input(
                        "Date *",
                        value=current,
                        min_value=min(current, today),
                        max_value=max(current, BookingViewModel.latest_bookable_date(today)),
                        format="DD/MM/YYYY",
                    )
                    st.caption(f"Selected date: {Ui.format_date(booking_date)}")
                    start, end = BookingManagePage._time_inputs(
                        f"edit_{booking.booking_id}", booking.start_time, booking.end_time
                    )
                else:
                    st.caption(
                        "Only the reason can change: "
                        + (
                            "session places follow the session timetable."
                            if booking.slot_id
                            else f"{booking.status} bookings cannot be rescheduled."
                        )
                    )
                reason = st.text_area(
                    "Reason for booking *", value=booking.reason or "", max_chars=200
                )
                submitted = st.form_submit_button("Save changes", type="primary", icon=":material/save:")

        if not submitted:
            return
        changes = BookingUpdate(reason=reason)
        if reschedulable:
            moved = (resource.resource_id, booking_date.isoformat()) != (
                booking.resource_id, booking.booking_date
            )
            closure = BookingViewModel(api).closure_reason(resource.resource_id, booking_date)
            if moved and closure is not None:
                st.error(
                    f"{resource.name} is closed on {Ui.format_date(booking_date)}"
                    + (f" ({closure})" if closure else "")
                    + ". Choose another date or resource.",
                    icon=":material/event_busy:",
                )
                return
            changes = BookingUpdate(
                resource_id=resource.resource_id,
                booking_date=booking_date,
                start_time=start,
                end_time=end,
                reason=reason,
            )
        try:
            BookingViewModel(api).update_booking(user, booking.booking_id, changes)
        except Exception as error:  # noqa: BLE001
            Ui.show_error(error)
        else:
            st.session_state.pop("selected_booking_mode", None)
            Ui.flash(f"Booking {booking.booking_id} updated.")
            st.rerun()

    @staticmethod
    @st.dialog("Cancel this booking?", dismissible=False, icon=":material/warning:")
    def _cancel_dialog(user: User, booking_id: int) -> None:
        with BookingViewModel.dialog_api() as api:
            BookingManagePage._render_cancel_dialog(api, user, booking_id)

    @staticmethod
    def _render_cancel_dialog(api, user: User, booking_id: int) -> None:
        booking = BookingViewModel(api).get_booking(user, booking_id)
        if booking is None:
            st.error("This booking is no longer available.")
            if st.button("Close"):
                st.session_state.pop("pending_cancel_booking_id", None)
                st.rerun()
            return

        st.write(
            f"Cancel booking **#{booking.booking_id}** for **{booking.resource_name}** "
            f"on **{Ui.format_date(booking.booking_date)}**?"
        )
        confirm, keep = st.columns(2)
        if confirm.button("Yes, cancel booking", type="primary", width="stretch"):
            try:
                BookingViewModel(api).cancel_booking(user, booking_id)
            except Exception as error:  # noqa: BLE001
                Ui.show_error(error)
            else:
                st.session_state.pop("pending_cancel_booking_id", None)
                st.session_state.pop("selected_booking_mode", None)
                Ui.flash(f"Booking {booking_id} cancelled.")
                st.rerun()
        if keep.button("Keep booking", width="stretch"):
            st.session_state.pop("pending_cancel_booking_id", None)
            st.rerun()

    @staticmethod
    @st.dialog("Delete cancelled booking?", dismissible=False, icon=":material/delete:")
    def _delete_dialog(user: User, booking_id: int) -> None:
        with BookingViewModel.dialog_api() as api:
            BookingManagePage._render_delete_dialog(api, user, booking_id)

    @staticmethod
    def _render_delete_dialog(api, user: User, booking_id: int) -> None:
        booking = BookingViewModel(api).get_booking(user, booking_id)
        if booking is None:
            st.error("This booking is no longer available.")
            if st.button("Close"):
                st.session_state.pop("pending_delete_booking_id", None)
                st.rerun()
            return

        st.warning(
            f"Booking #{booking.booking_id} will be permanently deleted. This cannot be undone."
        )
        confirm, keep = st.columns(2)
        if confirm.button("Delete booking", type="primary", width="stretch"):
            try:
                BookingViewModel(api).delete_booking(user, booking_id)
            except Exception as error:  # noqa: BLE001
                Ui.show_error(error)
            else:
                st.session_state.pop("pending_delete_booking_id", None)
                st.session_state.pop("selected_booking_id", None)
                st.session_state.pop("selected_booking_mode", None)
                Ui.flash(f"Booking {booking_id} deleted.")
                st.rerun()
        if keep.button("Keep booking", width="stretch"):
            st.session_state.pop("pending_delete_booking_id", None)
            st.rerun()

    @staticmethod
    def _request_cancel(booking: Booking) -> None:
        st.session_state["pending_cancel_booking_id"] = booking.booking_id
        st.rerun()

    @staticmethod
    def _request_delete(booking: Booking) -> None:
        st.session_state["pending_delete_booking_id"] = booking.booking_id
        st.rerun()

    @staticmethod
    def _record_attendance(api, user: User, booking: Booking) -> None:
        outcome = st.radio(
            "Record attendance",
            ["Attended", "No-show"],
            key=f"att_{booking.booking_id}",
            horizontal=True,
        )
        if st.button("Save attendance", key=f"save_att_{booking.booking_id}"):
            try:
                BookingViewModel(api).record_attendance(user, booking.booking_id, outcome)
            except Exception as error:  # noqa: BLE001
                Ui.show_error(error)
            else:
                Ui.flash(f"Booking {booking.booking_id} marked {outcome}.")
                st.rerun()

    @staticmethod
    def _support_button(booking: Booking) -> None:
        st.button(
            "Request support",
            key=f"support_{booking.booking_id}",
            disabled=True,
            help="Support requests are coming soon.",
        )

    @staticmethod
    def _booking_summary(booking: Booking) -> str:
        return (
            f"#{booking.booking_id} · {Ui.format_date(booking.booking_date)} · "
            f"{Ui.format_time(booking.start_time)}–{Ui.format_time(booking.end_time)} · "
            f"{booking.resource_name} · {booking.status}"
        )

    @staticmethod
    def _render_history_cards(
        api,
        bookings: list[Booking],
        user: User,
        *,
        allow_delete: bool = False,
    ) -> None:
        if not bookings:
            Ui.note("No bookings in this section.")
            return
        for booking in bookings:
            with st.container(border=True):
                st.markdown(f"### {BookingManagePage._booking_summary(booking)}")
                st.caption(
                    f"Created on {Ui.format_date(booking.created_at)} · "
                    f"For {booking.attendee_name} · {booking.reason or 'No reason provided'}"
                )
                BookingManagePage._support_button(booking)
                if (
                    allow_delete
                    and AuthViewModel.booking_access_for(user, booking).can_delete
                    and st.button(
                        "Delete cancelled booking",
                        key=f"delete_{booking.booking_id}",
                    )
                ):
                    BookingManagePage._request_delete(booking)
                if (
                    booking.status == "Booked"
                    and AuthViewModel.access_for(user).can_record_attendance
                    and date.fromisoformat(booking.booking_date) <= date.today()
                ):
                    BookingManagePage._record_attendance(api, user, booking)

    @staticmethod
    def _render_active_list(
        bookings: list[Booking], user: User, unavailable: set[int] | frozenset = frozenset()
    ) -> None:
        _, find = st.columns([5, 1])
        if find.button(
            "Find bookings",
            key="manage_find_bookings",
            width="stretch",
            on_click=Ui.clear_booking_navigation_state,
        ):
            st.switch_page(st.session_state["_pages"]["search"])

        if not bookings:
            Ui.note("No active bookings.")
        for booking in bookings:
            access = AuthViewModel.booking_access_for(user, booking)
            row = st.columns([8, 1] if access.can_cancel else [1])
            if row[0].button(
                f"{booking.resource_name} | {Ui.format_date(booking.booking_date)} | "
                f"{Ui.format_time(booking.start_time)}–{Ui.format_time(booking.end_time)}"
                + (" | Resource unavailable" if booking.booking_id in unavailable else ""),
                key=f"open_active_{booking.booking_id}",
                help=(
                    "Click to modify this booking."
                    if access.can_update
                    else "Click to view this booking."
                ),
                width="stretch",
            ):
                Ui.navigate_to_booking(
                    booking.booking_id,
                    mode="modify" if access.can_update else "view",
                    tab=_TAB_LABELS["active"],
                )
            if access.can_cancel and row[1].button(
                "Cancel",
                key=f"cancel_active_{booking.booking_id}",
                help="Open a confirmation before cancelling.",
                width="stretch",
            ):
                BookingManagePage._request_cancel(booking)
            st.caption(f"Created on {Ui.format_date(booking.created_at)}")

        if AuthViewModel.access_for(user).can_create_booking and st.button(
            "New booking",
            key="manage_new_booking",
            type="primary",
            on_click=Ui.clear_booking_navigation_state,
        ):
            st.switch_page(st.session_state["_pages"]["create"])

    @staticmethod
    def _render_selected_booking(api, user: User, booking: Booking) -> None:
        category = Ui.booking_category(booking)
        st.button(
            "← Back to booking lists",
            key="back_to_booking_lists",
            on_click=BookingManagePage._clear_selection,
        )
        alert = BookingViewModel(api).unavailable_alerts_by_booking(user).get(booking.booking_id)
        BookingManagePage._render_details(booking, alert.message if alert else None)
        if alert:
            st.caption(
                f":material/warning: {alert.message} Change the date or resource below, "
                "or switch to a suggestion from the dashboard."
            )
        if booking.slot_id:
            slot = BookingViewModel(api).session_slot(booking.slot_id)
            if slot is not None:
                with st.expander("Session places and attendees"):
                    SessionsPage.render_panel(api, user, slot)

        if category == "active":
            access = AuthViewModel.booking_access_for(user, booking)
            if access.can_update:
                mode = st.session_state.get("selected_booking_mode", "view")
                if mode == "modify":
                    BookingManagePage._render_edit(api, user, booking)
                    if access.can_cancel and st.button(
                        "Cancel this booking",
                        key=f"cancel_selected_{booking.booking_id}",
                    ):
                        BookingManagePage._request_cancel(booking)
                else:
                    modify, cancel = st.columns(2)
                    if modify.button(
                        "EDIT booking",
                        key=f"modify_selected_{booking.booking_id}",
                        type="primary",
                        width="stretch",
                    ):
                        st.session_state["selected_booking_mode"] = "modify"
                        st.rerun()
                    if access.can_cancel and cancel.button(
                        "Cancel booking",
                        key=f"cancel_selected_{booking.booking_id}",
                        width="stretch",
                    ):
                        BookingManagePage._request_cancel(booking)
            elif not access.can_read:
                st.error("You cannot access this booking.", icon=":material/block:")
        elif category == "cancelled":
            BookingManagePage._support_button(booking)
            if AuthViewModel.booking_access_for(user, booking).can_delete and st.button(
                "Delete cancelled booking",
                key=f"delete_selected_{booking.booking_id}",
            ):
                BookingManagePage._request_delete(booking)
        else:
            BookingManagePage._support_button(booking)
            if (
                booking.status == "Booked"
                and AuthViewModel.access_for(user).can_record_attendance
                and date.fromisoformat(booking.booking_date) <= date.today()
            ):
                BookingManagePage._record_attendance(api, user, booking)

    @staticmethod
    def _clear_selection() -> None:
        Ui.clear_booking_navigation_state()
        st.session_state["manage_default_tab"] = _TAB_LABELS["active"]

    @staticmethod
    def _render_id_lookup(api, user: User) -> None:
        if user.role == "Student":
            return
        with st.expander("Open a booking by ID"):
            booking_id = st.number_input(
                "Booking ID",
                min_value=1,
                step=1,
                value=None,
                key="manage_booking_lookup",
            )
            if booking_id and st.button("Open booking", key="open_booking_lookup"):
                booking = BookingViewModel(api).get_booking(user, int(booking_id))
                if booking is None:
                    Ui.note(f"Booking {int(booking_id)} was not found.")
                else:
                    category = Ui.booking_category(booking)
                    tab = _TAB_LABELS[category]
                    Ui.navigate_to_booking(
                        booking.booking_id,
                        mode="view",
                        tab=tab,
                    )

    @staticmethod
    def render(api, user: User) -> None:
        title = "Booking details" if user.role == "Manager" else "Manage bookings"
        description = (
            "View bookings by status. Manager access is read-only."
            if user.role == "Manager"
            else "Browse active, cancelled, and past bookings. Actions remain role-restricted."
        )
        Ui.page_header(title, description, icon=":material/edit_calendar:")
        Ui.show_flash()

        cancel_id = st.session_state.get("pending_cancel_booking_id")
        if cancel_id is not None:
            BookingManagePage._cancel_dialog(user, cancel_id)
        delete_id = st.session_state.get("pending_delete_booking_id")
        if delete_id is not None:
            BookingManagePage._delete_dialog(user, delete_id)

        if "selected_booking_id" in st.session_state:
            st.session_state.pop("manage_booking_tabs", None)
        selected_id = st.session_state.get("selected_booking_id")
        if selected_id is not None:
            booking = BookingViewModel(api).get_booking(user, int(selected_id))
            if booking is None:
                Ui.note("That booking was not found or is not available to your role.")
                st.session_state.pop("selected_booking_id", None)
                st.session_state.pop("selected_booking_mode", None)
                return
            BookingManagePage._render_selected_booking(api, user, booking)
            return

        bookings = BookingViewModel(api).search_bookings(user, BookingFilters(limit=501))
        if len(bookings) > 500:
            bookings = bookings[:500]
            st.caption("Showing the latest 500 bookings. Use Find bookings to narrow the results.")
        categories = Ui.categorize_bookings(bookings)
        sort_by = Ui.sort_picker("manage_bookings")
        categories = {key: Ui.sort_bookings(items, sort_by) for key, items in categories.items()}

        default_tab = st.session_state.pop("manage_default_tab", _TAB_LABELS["active"])
        tabs = st.tabs(
            [_TAB_LABELS["active"], _TAB_LABELS["cancelled"], _TAB_LABELS["past"]],
            default=default_tab,
            key="manage_booking_tabs",
        )
        with tabs[0]:
            BookingManagePage._render_active_list(
                categories["active"],
                user,
                set(BookingViewModel(api).unavailable_alerts_by_booking(user)),
            )
        with tabs[1]:
            BookingManagePage._render_history_cards(
                api, categories["cancelled"], user, allow_delete=True
            )
        with tabs[2]:
            BookingManagePage._render_history_cards(api, categories["past"], user)
        BookingManagePage._render_id_lookup(api, user)
