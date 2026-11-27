"""Bookings page: search, create, and manage bookings according to role."""

from datetime import date, datetime

import pandas as pd
import streamlit as st

from booking_app import auth, ui
from booking_app.models import BOOKING_STATUSES, Booking, BookingFilters, BookingInput, BookingUpdate, User
from booking_app.services import booking_service, reference_service, search_service
from booking_app.validation import (
    format_minutes,
    free_end_times,
    free_start_times,
    latest_bookable_date,
    slot_times,
)

_RESULT_LIMIT = 500
_ANY = "Any"


def _bookings_table(bookings: list[Booking]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "ID": b.booking_id,
                "Date": b.booking_date,
                "Start": b.start_time,
                "End": b.end_time,
                "Resource": b.resource_name,
                "Type": b.resource_type,
                "Status": b.status,
                "Kind": "Session seat" if b.slot_id else "Individual",
                "For": f"{b.attendee_name} ({b.attendee_id})",
                "Booked by": b.booked_by_name,
                "Department": b.department,
                "Course": b.course or "—",
                "Reason": b.reason or "",
            }
            for b in bookings
        ]
    )


def _resource_label(resource) -> str:
    return f"{resource.name} · {resource.resource_type} · seats {resource.capacity}"


def _render_search(connection, user: User) -> None:
    resources = reference_service.list_resources(connection)
    resource_names = {r.name: r.resource_id for r in resources}
    if user.role == "Student":
        st.caption("You can see your own bookings only.")

    with st.form("search"):
        col1, col2, col3 = st.columns(3)
        booking_id = col1.number_input("Booking ID", min_value=1, step=1, value=None)
        start = col2.date_input("From date", value=None, format="DD/MM/YYYY")
        end = col3.date_input("To date", value=None, format="DD/MM/YYYY")
        col4, col5 = st.columns(2)
        resource = col4.selectbox("Resource", [_ANY, *resource_names])
        status = col5.selectbox("Status", [_ANY, *BOOKING_STATUSES])
        department = course = _ANY
        if user.role != "Student":
            col6, col7 = st.columns(2)
            department = col6.selectbox(
                "Department", [_ANY, *reference_service.list_departments(connection)]
            )
            course = col7.selectbox("Course", [_ANY, *reference_service.list_courses(connection)])
        st.form_submit_button("Search", type="primary")

    if start and end and end < start:
        st.error("The 'To date' must be on or after the 'From date'.", icon="⚠️")
        return
    filters = BookingFilters(
        booking_id=int(booking_id) if booking_id else None,
        start_date=start,
        end_date=end,
        resource_id=resource_names.get(resource),
        status=None if status == _ANY else status,
        department=None if department == _ANY else department,
        course=None if course == _ANY else course,
        limit=_RESULT_LIMIT + 1,
    )
    results = search_service.search_bookings(connection, user, filters)
    if not results:
        st.info("No bookings match these filters.")
        return
    shown = results[:_RESULT_LIMIT]
    note = f" (showing the latest {_RESULT_LIMIT}; narrow the filters to see others)" if len(results) > _RESULT_LIMIT else ""
    st.write(f"**{len(shown)} booking(s)**{note}")
    st.dataframe(_bookings_table(shown), hide_index=True, width="stretch")


def _time_inputs(prefix: str, start_default: str = "09:00", end_default: str = "10:00"):
    times = slot_times()
    col1, col2 = st.columns(2)
    start = col1.selectbox("Start time *", times[:-1], index=times.index(start_default)
                           if start_default in times[:-1] else 0, key=f"{prefix}_start")
    end = col2.selectbox("End time *", times[1:], index=times[1:].index(end_default)
                         if end_default in times[1:] else 0, key=f"{prefix}_end")
    return start, end


def _render_availability(busy: list[tuple[str, str]], resource_name: str, day: date) -> None:
    if busy:
        taken = ", ".join(f"{s}–{e}" for s, e in busy)
        st.warning(f"**Already booked** on {resource_name}, {day:%a %d %b}: {taken}", icon="⛔")
    else:
        st.info(f"{resource_name} is free all day on {day:%a %d %b}.", icon="✅")


def _render_create(connection, user: User) -> None:
    resources = reference_service.list_resources(connection, active_only=True)
    now = datetime.now()
    today = now.date()
    st.caption(
        "Fields marked * are required. Bookings run 08:00–20:00 in 30-minute steps, "
        "for 30 minutes to 4 hours, from today up to six months ahead. "
        "Only free times are offered."
    )
    col1, col2 = st.columns(2)
    resource = col1.selectbox("Resource *", resources, format_func=_resource_label, key="create_resource")
    booking_date = col2.date_input(
        "Date *", value=today, min_value=today, max_value=latest_bookable_date(today),
        format="DD/MM/YYYY", key="create_date",
    )

    busy = booking_service.busy_intervals(connection, resource.resource_id, booking_date)
    _render_availability(busy, resource.name, booking_date)
    earliest = None
    if booking_date == today:
        minute = now.hour * 60 + now.minute
        earliest = format_minutes(-(-minute // 30) * 30)  # next half hour
    starts = free_start_times(busy, earliest)
    if not starts:
        st.error("No free times left on this day. Choose another date or resource.", icon="⛔")
        return

    col3, col4 = st.columns(2)
    start = col3.selectbox("Start time *", starts, key="create_start")
    end = col4.selectbox("End time *", free_end_times(start, busy), key="create_end")
    booked_for = None
    if auth.can_book_for_others(user):
        students = reference_service.list_students(connection)
        booked_for = st.selectbox(
            "Book for", [None, *students],
            format_func=lambda s: "Myself" if s is None else f"{s.display_name} ({s.institutional_id})",
            help="Staff can make a booking on behalf of a student.",
            key="create_for",
        )
    reason = st.text_area("Reason for booking *", max_chars=200, key="create_reason")
    submitted = st.button("Create booking", type="primary", key="create_submit")

    if submitted:
        try:
            booking = booking_service.create_booking(
                connection,
                user,
                BookingInput(
                    resource_id=resource.resource_id,
                    booking_date=booking_date,
                    start_time=start,
                    end_time=end,
                    reason=reason,
                    booked_for_user_id=booked_for.user_id if booked_for else None,
                ),
            )
        except Exception as error:  # noqa: BLE001 - shown to the user
            ui.show_error(error)
        else:
            ui.flash(
                f"Booking {booking.booking_id} created: {booking.resource_name} on "
                f"{booking.booking_date}, {booking.start_time}–{booking.end_time}."
            )
            st.rerun()


def _pick_booking(connection, user: User) -> Booking | None:
    if user.role == "Student":
        own = search_service.search_bookings(connection, user, BookingFilters(limit=200))
        if not own:
            st.info("You have no bookings yet.")
            return None
        return st.selectbox(
            "Your booking",
            own,
            format_func=lambda b: f"#{b.booking_id} · {b.booking_date} {b.start_time}–{b.end_time} · {b.resource_name} · {b.status}",
        )
    booking_id = st.number_input("Booking ID", min_value=1, step=1, value=None,
                                 help="Find an ID on the 'Find bookings' tab.")
    if not booking_id:
        return None
    booking = search_service.get_booking(connection, user, int(booking_id))
    if booking is None:
        st.warning(f"Booking {int(booking_id)} was not found.")
    return booking


def _render_details(booking: Booking) -> None:
    col1, col2, col3 = st.columns(3)
    col1.markdown(f"**Booking #{booking.booking_id}**  \n{booking.status}")
    col2.markdown(
        f"**{booking.resource_name}**  \n{booking.booking_date}, {booking.start_time}–{booking.end_time}"
    )
    col3.markdown(f"**For** {booking.attendee_name} ({booking.attendee_id})  \nBooked by {booking.booked_by_name}")
    st.markdown(
        f"Department: {booking.department} · Course: {booking.course or '—'}"
        + (" · Session place" if booking.slot_id else "")
        + (" · Course booking" if booking.course_booking else "")
    )
    st.markdown(f"Reason: {booking.reason or '—'}")


def _render_edit(connection, user: User, booking: Booking) -> None:
    today = date.today()
    resources = reference_service.list_resources(connection, active_only=True)
    reschedulable = booking.status == "Booked" and booking.slot_id is None
    with st.form(f"edit_{booking.booking_id}"):
        st.markdown("**Change booking**")
        if reschedulable:
            ids = [r.resource_id for r in resources]
            resource = st.selectbox(
                "Resource *", resources, format_func=_resource_label,
                index=ids.index(booking.resource_id) if booking.resource_id in ids else 0,
            )
            current = date.fromisoformat(booking.booking_date)
            booking_date = st.date_input(
                "Date *", value=current, min_value=min(current, today),
                max_value=max(current, latest_bookable_date(today)), format="DD/MM/YYYY",
            )
            start, end = _time_inputs(f"edit_{booking.booking_id}", booking.start_time, booking.end_time)
        else:
            st.caption(
                "Only the reason can change: "
                + ("session places follow the session timetable." if booking.slot_id
                   else f"{booking.status} bookings cannot be rescheduled.")
            )
        reason = st.text_area("Reason for booking *", value=booking.reason or "", max_chars=200)
        submitted = st.form_submit_button("Save changes", type="primary")

    if submitted:
        changes = BookingUpdate(reason=reason)
        if reschedulable:
            changes = BookingUpdate(
                resource_id=resource.resource_id, booking_date=booking_date,
                start_time=start, end_time=end, reason=reason,
            )
        try:
            booking_service.update_booking(connection, user, booking.booking_id, changes)
        except Exception as error:  # noqa: BLE001
            ui.show_error(error)
        else:
            ui.flash(f"Booking {booking.booking_id} updated.")
            st.rerun()


def _render_actions(connection, user: User, booking: Booking) -> None:
    today = date.today()
    columns = st.columns(3)

    if booking.status == "Booked" and auth.can_cancel(user, booking):
        with columns[0]:
            confirm = st.checkbox("I want to cancel this booking", key=f"cc_{booking.booking_id}")
            if st.button("Cancel booking", disabled=not confirm, key=f"cancel_{booking.booking_id}"):
                _run(lambda: booking_service.cancel_booking(connection, user, booking.booking_id),
                     f"Booking {booking.booking_id} cancelled.")

    if (booking.status == "Booked" and auth.can_record_attendance(user)
            and date.fromisoformat(booking.booking_date) <= today):
        with columns[1]:
            outcome = st.radio("Record attendance", ["Attended", "No-show"],
                               key=f"att_{booking.booking_id}", horizontal=True)
            if st.button("Save attendance", key=f"save_att_{booking.booking_id}"):
                _run(lambda: booking_service.update_booking(
                    connection, user, booking.booking_id, BookingUpdate(status=outcome)),
                    f"Booking {booking.booking_id} marked {outcome}.")

    if auth.can_delete(user, booking):
        with columns[2]:
            confirm = st.checkbox("Permanently delete", key=f"dc_{booking.booking_id}")
            if st.button("Delete booking", disabled=not confirm, type="primary",
                         key=f"delete_{booking.booking_id}"):
                _run(lambda: booking_service.delete_booking(connection, user, booking.booking_id),
                     f"Booking {booking.booking_id} deleted.")


def _run(action, message: str) -> None:
    try:
        action()
    except Exception as error:  # noqa: BLE001
        ui.show_error(error)
    else:
        ui.flash(message)
        st.rerun()


def _render_manage(connection, user: User) -> None:
    booking = _pick_booking(connection, user)
    if booking is None:
        return
    _render_details(booking)
    if not auth.can_update(user, booking):
        st.caption("You have read-only access to bookings.")
        return
    st.divider()
    _render_actions(connection, user, booking)
    st.divider()
    _render_edit(connection, user, booking)


def render_bookings_page(connection, user: User) -> None:
    st.title("Bookings")
    ui.show_flash()
    tab_names = ["Find bookings"]
    if auth.can_create(user):
        tab_names.append("New booking")
    tab_names.append("Manage a booking" if user.role != "Manager" else "Booking details")
    tabs = dict(zip(tab_names, st.tabs(tab_names)))

    with tabs["Find bookings"]:
        _render_search(connection, user)
    if "New booking" in tabs:
        with tabs["New booking"]:
            _render_create(connection, user)
    with tabs[tab_names[-1]]:
        _render_manage(connection, user)
