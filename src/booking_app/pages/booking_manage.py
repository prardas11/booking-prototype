"""Role-aware booking history, details, and management actions."""

from datetime import date

import streamlit as st

from booking_app import ui
from booking_app.models import (
    Booking,
    BookingUpdate,
    User,
)
from booking_app.viewmodels import auth_view_model, booking_view_model

_TAB_LABELS = {
    "active": "Active bookings",
    "cancelled": "Cancelled bookings",
    "past": "Past bookings",
}


def _resource_label(resource) -> str:
    return f"{resource.name} · {resource.resource_type} · seats {resource.capacity}"


def _time_inputs(
    prefix: str, start_default: str = "09:00", end_default: str = "10:00"
) -> tuple[str, str]:
    times = booking_view_model.booking_times()
    col1, col2 = st.columns(2)
    start = col1.selectbox(
        "🕒 Start time *",
        times[:-1],
        index=times.index(start_default) if start_default in times[:-1] else 0,
        key=f"{prefix}_start",
        format_func=ui.format_time,
    )
    end = col2.selectbox(
        "🕒 End time *",
        times[1:],
        index=times[1:].index(end_default) if end_default in times[1:] else 0,
        key=f"{prefix}_end",
        format_func=ui.format_time,
    )
    return start, end


def _render_details(booking: Booking) -> None:
    with st.container(border=True):
        col1, col2, col3 = st.columns(3)
        col1.markdown(f"**Booking #{booking.booking_id}**  \n{booking.status}")
        col2.markdown(
            f"**{booking.resource_name}**  \n"
            f"{ui.format_date(booking.booking_date)}, "
            f"{ui.format_time(booking.start_time)}–{ui.format_time(booking.end_time)}"
        )
        col3.markdown(
            f"**For** {booking.attendee_name} ({booking.attendee_id})  \n"
            f"Booked by {booking.booked_by_name}"
        )
        st.caption(
            f"Created on {ui.format_date(booking.created_at)} · "
            f"{booking.department} · {booking.course or 'No course'}"
        )
        st.markdown(
            ("Session place · " if booking.slot_id else "")
            + ("Course booking · " if booking.course_booking else "")
            + f"Reason: {booking.reason or '—'}"
        )


def _render_edit(connection, user: User, booking: Booking) -> None:
    today = date.today()
    resources = booking_view_model.resources(connection, active_only=True)
    reschedulable = booking.status == "Booked" and booking.slot_id is None
    with st.container(border=True):
        with st.form(f"edit_{booking.booking_id}"):
            st.subheader("EDIT booking")
            if reschedulable:
                resource_ids = [resource.resource_id for resource in resources]
                resource = st.selectbox(
                    "🏫 Resource *",
                    resources,
                    format_func=_resource_label,
                    index=(
                        resource_ids.index(booking.resource_id)
                        if booking.resource_id in resource_ids
                        else 0
                    ),
                )
                current = date.fromisoformat(booking.booking_date)
                booking_date = st.date_input(
                    "📅 Date *",
                    value=current,
                    min_value=min(current, today),
                    max_value=max(
                        current, booking_view_model.latest_bookable_date(today)
                    ),
                    format="DD/MM/YYYY",
                )
                st.caption(f"Selected date: {ui.format_date(booking_date)}")
                start, end = _time_inputs(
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
                "📝 Reason for booking *", value=booking.reason or "", max_chars=200
            )
            submitted = st.form_submit_button("💾 Save changes", type="primary")

    if not submitted:
        return
    changes = BookingUpdate(reason=reason)
    if reschedulable:
        changes = BookingUpdate(
            resource_id=resource.resource_id,
            booking_date=booking_date,
            start_time=start,
            end_time=end,
            reason=reason,
        )
    try:
        booking_view_model.update_booking(connection, user, booking.booking_id, changes)
    except Exception as error:  # noqa: BLE001
        ui.show_error(error)
    else:
        st.session_state.pop("selected_booking_mode", None)
        ui.flash(f"Booking {booking.booking_id} updated.")
        st.rerun()


@st.dialog("Cancel this booking?", dismissible=False, icon="⚠️")
def _cancel_dialog(user: User, booking_id: int) -> None:
    with booking_view_model.dialog_connection() as connection:
        _render_cancel_dialog(connection, user, booking_id)


def _render_cancel_dialog(connection, user: User, booking_id: int) -> None:
    booking = booking_view_model.get_booking(connection, user, booking_id)
    if booking is None:
        st.error("This booking is no longer available.")
        if st.button("Close"):
            st.session_state.pop("pending_cancel_booking_id", None)
            st.rerun()
        return

    st.write(
        f"Cancel booking **#{booking.booking_id}** for **{booking.resource_name}** "
        f"on **{ui.format_date(booking.booking_date)}**?"
    )
    confirm, keep = st.columns(2)
    if confirm.button("Yes, cancel booking", type="primary", width="stretch"):
        try:
            booking_view_model.cancel_booking(connection, user, booking_id)
        except Exception as error:  # noqa: BLE001
            ui.show_error(error)
        else:
            st.session_state.pop("pending_cancel_booking_id", None)
            st.session_state.pop("selected_booking_mode", None)
            ui.flash(f"Booking {booking_id} cancelled.")
            st.rerun()
    if keep.button("Keep booking", width="stretch"):
        st.session_state.pop("pending_cancel_booking_id", None)
        st.rerun()


@st.dialog("Delete cancelled booking?", dismissible=False, icon="🗑️")
def _delete_dialog(user: User, booking_id: int) -> None:
    with booking_view_model.dialog_connection() as connection:
        _render_delete_dialog(connection, user, booking_id)


def _render_delete_dialog(connection, user: User, booking_id: int) -> None:
    booking = booking_view_model.get_booking(connection, user, booking_id)
    if booking is None:
        st.error("This booking is no longer available.")
        if st.button("Close"):
            st.session_state.pop("pending_delete_booking_id", None)
            st.rerun()
        return

    st.warning(
        f"Booking #{booking.booking_id} will be permanently deleted. "
        "This cannot be undone."
    )
    confirm, keep = st.columns(2)
    if confirm.button("Delete booking", type="primary", width="stretch"):
        try:
            booking_view_model.delete_booking(connection, user, booking_id)
        except Exception as error:  # noqa: BLE001
            ui.show_error(error)
        else:
            st.session_state.pop("pending_delete_booking_id", None)
            st.session_state.pop("selected_booking_id", None)
            st.session_state.pop("selected_booking_mode", None)
            ui.flash(f"Booking {booking_id} deleted.")
            st.rerun()
    if keep.button("Keep booking", width="stretch"):
        st.session_state.pop("pending_delete_booking_id", None)
        st.rerun()


def _request_cancel(booking: Booking) -> None:
    st.session_state["pending_cancel_booking_id"] = booking.booking_id
    st.rerun()


def _request_delete(booking: Booking) -> None:
    st.session_state["pending_delete_booking_id"] = booking.booking_id
    st.rerun()


def _record_attendance(connection, user: User, booking: Booking) -> None:
    outcome = st.radio(
        "Record attendance",
        ["Attended", "No-show"],
        key=f"att_{booking.booking_id}",
        horizontal=True,
    )
    if st.button("✅ Save attendance", key=f"save_att_{booking.booking_id}"):
        try:
            booking_view_model.record_attendance(
                connection, user, booking.booking_id, outcome
            )
        except Exception as error:  # noqa: BLE001
            ui.show_error(error)
        else:
            ui.flash(f"Booking {booking.booking_id} marked {outcome}.")
            st.rerun()


def _support_button(booking: Booking) -> None:
    st.button(
        "🛟 Request support",
        key=f"support_{booking.booking_id}",
        disabled=True,
        help="Support requests are coming soon.",
    )


def _booking_summary(booking: Booking) -> str:
    return (
        f"#{booking.booking_id} · {ui.format_date(booking.booking_date)} · "
        f"{ui.format_time(booking.start_time)}–{ui.format_time(booking.end_time)} · "
        f"{booking.resource_name} · {booking.status}"
    )


def _render_history_cards(
    connection,
    bookings: list[Booking],
    user: User,
    *,
    allow_delete: bool = False,
) -> None:
    if not bookings:
        st.info("No bookings in this section.")
        return
    for booking in bookings:
        with st.container(border=True):
            st.markdown(f"### {_booking_summary(booking)}")
            st.caption(
                f"Created on {ui.format_date(booking.created_at)} · "
                f"For {booking.attendee_name} · {booking.reason or 'No reason provided'}"
            )
            _support_button(booking)
            if (
                allow_delete
                and auth_view_model.booking_access_for(user, booking).can_delete
                and st.button(
                    "🗑️ Delete cancelled booking",
                    key=f"delete_{booking.booking_id}",
                )
            ):
                _request_delete(booking)
            if (
                booking.status == "Booked"
                and auth_view_model.access_for(user).can_record_attendance
                and date.fromisoformat(booking.booking_date) <= date.today()
            ):
                _record_attendance(connection, user, booking)


def _render_active_list(bookings: list[Booking], user: User) -> None:
    _, find = st.columns([5, 1])
    if find.button(
        "Find bookings",
        key="manage_find_bookings",
        width="stretch",
        on_click=ui.clear_booking_navigation_state,
    ):
        st.switch_page(st.session_state["_pages"]["search"])

    if not bookings:
        st.info("No active bookings.")
    for booking in bookings:
        access = auth_view_model.booking_access_for(user, booking)
        row = st.columns([8, 1] if access.can_cancel else [1])
        if row[0].button(
            f"{booking.resource_name} | {ui.format_date(booking.booking_date)} | "
            f"{ui.format_time(booking.start_time)}–{ui.format_time(booking.end_time)}",
            key=f"open_active_{booking.booking_id}",
            help=(
                "Click to modify this booking."
                if access.can_update
                else "Click to view this booking."
            ),
            width="stretch",
        ):
            ui.navigate_to_booking(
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
            _request_cancel(booking)
        st.caption(f"Created on {ui.format_date(booking.created_at)}")

    if auth_view_model.access_for(user).can_create_booking and st.button(
        "New booking",
        key="manage_new_booking",
        type="primary",
        on_click=ui.clear_booking_navigation_state,
    ):
        st.switch_page(st.session_state["_pages"]["create"])


def _render_selected_booking(connection, user: User, booking: Booking) -> None:
    category = ui.booking_category(booking)
    st.button(
        "← Back to booking lists",
        key="back_to_booking_lists",
        on_click=_clear_selection,
    )
    _render_details(booking)

    if category == "active":
        access = auth_view_model.booking_access_for(user, booking)
        if access.can_update:
            mode = st.session_state.get("selected_booking_mode", "view")
            if mode == "modify":
                _render_edit(connection, user, booking)
                if access.can_cancel and st.button(
                    "🚫 Cancel this booking",
                    key=f"cancel_selected_{booking.booking_id}",
                ):
                    _request_cancel(booking)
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
                    "🚫 Cancel booking",
                    key=f"cancel_selected_{booking.booking_id}",
                    width="stretch",
                ):
                    _request_cancel(booking)
        elif not access.can_read:
            st.error("You cannot access this booking.", icon="🚫")
    elif category == "cancelled":
        _support_button(booking)
        if auth_view_model.booking_access_for(user, booking).can_delete and st.button(
            "🗑️ Delete cancelled booking",
            key=f"delete_selected_{booking.booking_id}",
        ):
            _request_delete(booking)
    else:
        _support_button(booking)
        if (
            booking.status == "Booked"
            and auth_view_model.access_for(user).can_record_attendance
            and date.fromisoformat(booking.booking_date) <= date.today()
        ):
            _record_attendance(connection, user, booking)


def _clear_selection() -> None:
    ui.clear_booking_navigation_state()
    st.session_state["manage_default_tab"] = _TAB_LABELS["active"]


def _render_id_lookup(connection, user: User) -> None:
    if user.role == "Student":
        return
    with st.expander("🔎 Open a booking by ID"):
        booking_id = st.number_input(
            "Booking ID",
            min_value=1,
            step=1,
            value=None,
            key="manage_booking_lookup",
        )
        if booking_id and st.button("Open booking", key="open_booking_lookup"):
            booking = booking_view_model.get_booking(connection, user, int(booking_id))
            if booking is None:
                st.warning(f"Booking {int(booking_id)} was not found.")
            else:
                category = ui.booking_category(booking)
                tab = _TAB_LABELS[category]
                ui.navigate_to_booking(
                    booking.booking_id,
                    mode="view",
                    tab=tab,
                )


def render_booking_manage_page(connection, user: User) -> None:
    title = "Booking details" if user.role == "Manager" else "Manage bookings"
    description = (
        "View bookings by status. Manager access is read-only."
        if user.role == "Manager"
        else "Browse active, cancelled, and past bookings. Actions remain role-restricted."
    )
    ui.page_header(title, description, icon="🧾")
    ui.show_flash()

    cancel_id = st.session_state.get("pending_cancel_booking_id")
    if cancel_id is not None:
        _cancel_dialog(user, cancel_id)
    delete_id = st.session_state.get("pending_delete_booking_id")
    if delete_id is not None:
        _delete_dialog(user, delete_id)

    if "selected_booking_id" in st.session_state:
        st.session_state.pop("manage_booking_tabs", None)
    selected_id = st.session_state.get("selected_booking_id")
    if selected_id is not None:
        booking = booking_view_model.get_booking(connection, user, int(selected_id))
        if booking is None:
            st.warning("That booking was not found or is not available to your role.")
            st.session_state.pop("selected_booking_id", None)
            st.session_state.pop("selected_booking_mode", None)
            return
        _render_selected_booking(connection, user, booking)
        return

    bookings = booking_view_model.search_bookings(
        connection, user, BookingFilters(limit=501)
    )
    if len(bookings) > 500:
        bookings = bookings[:500]
        st.caption(
            "Showing the latest 500 bookings. Use Find bookings to narrow the results."
        )
    categories = ui.categorize_bookings(bookings)
    sort_by = ui.sort_picker("manage_bookings")
    categories = {
        key: ui.sort_bookings(items, sort_by)
        for key, items in categories.items()
    }

    default_tab = st.session_state.pop("manage_default_tab", _TAB_LABELS["active"])
    tabs = st.tabs(
        [_TAB_LABELS["active"], _TAB_LABELS["cancelled"], _TAB_LABELS["past"]],
        default=default_tab,
        key="manage_booking_tabs",
    )
    with tabs[0]:
        _render_active_list(categories["active"], user)
    with tabs[1]:
        _render_history_cards(
            connection, categories["cancelled"], user, allow_delete=True
        )
    with tabs[2]:
        _render_history_cards(connection, categories["past"], user)
    _render_id_lookup(connection, user)
