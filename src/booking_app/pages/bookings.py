"""Bookings page: search, create, and manage bookings according to role."""

from datetime import date, datetime

import pandas as pd
import streamlit as st

from booking_app import auth, ui
from booking_app.models import (
    BOOKING_STATUSES,
    Booking,
    BookingFilters,
    BookingInput,
    BookingUpdate,
    SessionSlot,
    User,
)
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
_INDIVIDUAL = "Individual booking (choose your own time)"
_SESSION = "Place in a timetabled session"
_SESSION_TYPE = "Academic Support Session"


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
                "Kind": _kind(b),
                "For": f"{b.attendee_name} ({b.attendee_id})",
                "Booked by": b.booked_by_name,
                "Department": b.department,
                "Course": b.course or "—",
                "Reason": b.reason or "",
            }
            for b in bookings
        ]
    )


def _kind(booking: Booking) -> str:
    """How a booking is labelled everywhere, so session places stand out from ad-hoc ones."""
    return "Session place" if booking.slot_id else "Individual"


def _slot_label(slot: SessionSlot) -> str:
    day = date.fromisoformat(slot.session_date)
    places = "Full" if slot.is_full else f"{slot.seats_left} of {slot.max_attendees} places left"
    return f"{day:%a %d %b %Y} · {slot.start_time}–{slot.end_time} · {places}"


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


def _booked_for_picker(connection, user: User, key: str) -> User | None:
    """Staff can book on behalf of a student (BR-36); everyone else books for themselves."""
    if not auth.can_book_for_others(user):
        return None
    students = reference_service.list_students(connection)
    return st.selectbox(
        "Book for", [None, *students],
        format_func=lambda s: "Myself" if s is None else f"{s.display_name} ({s.institutional_id})",
        help="Staff can make a booking on behalf of a student.",
        key=key,
    )


def _render_session_create(connection, user: User) -> None:
    """Book a place in a timetabled session. The slot fixes resource, date and times."""
    slots = reference_service.list_upcoming_session_slots(connection)
    if not slots:
        st.info("There are no upcoming timetabled sessions to book.", icon="ℹ️")
        return
    st.caption(
        "Fields marked * are required. Each place is one seat. A session's resource, "
        "date and times come from the timetable, so they can't be changed here."
    )
    by_id = {slot.slot_id: slot for slot in slots}
    session_names = list(dict.fromkeys(slot.resource_name for slot in slots))
    col1, col2 = st.columns(2)
    session_name = col1.selectbox("Session *", session_names, key="session_resource")
    slot_id = col2.selectbox(
        "Date and time *",
        [slot.slot_id for slot in slots if slot.resource_name == session_name],
        format_func=lambda sid: _slot_label(by_id[sid]),
        key="session_slot",
    )
    slot = by_id[slot_id]

    st.markdown("**Session details** (read-only)")
    day = date.fromisoformat(slot.session_date)
    col3, col4, col5, col6 = st.columns(4)
    col3.text_input("Resource", slot.resource_name, disabled=True)
    col4.text_input("Date", f"{day:%a %d %b %Y}", disabled=True)
    col5.text_input("Time", f"{slot.start_time}–{slot.end_time}", disabled=True)
    col6.text_input(
        "Places", f"{slot.seats_left} left of {slot.max_attendees}", disabled=True
    )
    if slot.is_full:
        st.warning(
            "This session is full. Choose another date or time; a place may free up "
            "if someone cancels.",
            icon="⛔",
        )

    booked_for = _booked_for_picker(connection, user, "session_for")
    reason = st.text_area(
        "Reason for booking *", value="Attending the timetabled session",
        max_chars=200, key="session_reason",
    )
    if st.button("Book a place", type="primary", key="session_submit"):
        try:
            booking = booking_service.create_booking(
                connection,
                user,
                BookingInput.for_slot(
                    slot, reason, booked_for.user_id if booked_for else None
                ),
            )
        except Exception as error:  # noqa: BLE001 - shown to the user
            ui.show_error(error)
        else:
            ui.flash(
                f"Booking {booking.booking_id} created: a place in {booking.resource_name} "
                f"on {booking.booking_date}, {booking.start_time}–{booking.end_time}."
            )
            st.rerun()


def _render_create(connection, user: User) -> None:
    kind = st.radio(
        "What do you want to book? *", [_INDIVIDUAL, _SESSION], horizontal=True,
        key="create_kind",
        help="Timetabled sessions have fixed times and a limited number of places.",
    )
    if kind == _SESSION:
        _render_session_create(connection, user)
        return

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
    if resource.resource_type == _SESSION_TYPE:
        st.caption(f"Joining a timetabled session? Choose **{_SESSION}** above.")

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
    booked_for = _booked_for_picker(connection, user, "create_for")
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
            format_func=lambda b: (
                f"#{b.booking_id} · {_kind(b)} · {b.booking_date} {b.start_time}–{b.end_time}"
                f" · {b.resource_name} · {b.status}"
            ),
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


def _render_session_panel(connection, user: User, slot: SessionSlot) -> None:
    """Capacity and attendees for one session. Students only see their own place (BR-02)."""
    day = date.fromisoformat(slot.session_date)
    st.markdown(
        f"**{slot.resource_name}** · {day:%a %d %b %Y}, {slot.start_time}–{slot.end_time}"
        + (" · Booked for a whole course" if slot.course_booked else "")
    )
    col1, col2, col3 = st.columns(3)
    col1.metric("Places taken", slot.seats_taken)
    col2.metric("Places left", "Full" if slot.is_full else slot.seats_left)
    col3.metric("Capacity", slot.max_attendees)
    st.caption(
        "Places taken counts Booked, Attended and No-show places. "
        "Cancelled places don't count, so they free a seat."
    )

    places = search_service.search_bookings(connection, user, BookingFilters(slot_id=slot.slot_id))
    if user.role == "Student":
        st.caption("Other attendees are private, so you can see your own place only.")
        if not places:
            st.info("You don't have a place in this session.")
            return
    elif not places:
        st.info("Nobody has booked this session yet.")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Booking ID": b.booking_id,
                    "Attendee": f"{b.attendee_name} ({b.attendee_id})",
                    "Status": b.status,
                    "Counts towards capacity": "Yes" if b.is_active else "No (cancelled)",
                    "Booked by": b.booked_by_name,
                }
                for b in sorted(places, key=lambda b: (not b.is_active, b.booking_id))
            ]
        ),
        hide_index=True,
        width="stretch",
    )


def _render_sessions(connection, user: User) -> None:
    """Browse timetabled sessions and see their capacity and attendees."""
    when = st.radio(
        "Sessions to show", ["Upcoming", "Past and in progress"], horizontal=True,
        key="sessions_when",
    )
    upcoming = reference_service.list_upcoming_session_slots(connection)
    if when == "Upcoming":
        slots = upcoming
    else:
        upcoming_ids = {slot.slot_id for slot in upcoming}
        slots = [
            slot
            for slot in reference_service.list_session_slots(connection, end_date=date.today())
            if slot.slot_id not in upcoming_ids
        ][::-1]  # most recent first
    if not slots:
        st.info("There are no sessions to show.")
        return

    by_id = {slot.slot_id: slot for slot in slots}
    session_names = list(dict.fromkeys(slot.resource_name for slot in slots))
    col1, col2 = st.columns(2)
    session_name = col1.selectbox("Session", session_names, key="sessions_resource")
    slot_id = col2.selectbox(
        "Date and time",
        [slot.slot_id for slot in slots if slot.resource_name == session_name],
        format_func=lambda sid: _slot_label(by_id[sid]),
        key="sessions_slot",
    )
    _render_session_panel(connection, user, by_id[slot_id])


def _render_manage(connection, user: User) -> None:
    booking = _pick_booking(connection, user)
    if booking is None:
        return
    _render_details(booking)
    if booking.slot_id:
        slot = reference_service.get_session_slot(connection, booking.slot_id)
        if slot is not None:
            with st.expander("Session places and attendees"):
                _render_session_panel(connection, user, slot)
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
    tab_names.append("Sessions")
    manage_tab = "Manage a booking" if user.role != "Manager" else "Booking details"
    tab_names.append(manage_tab)
    tabs = dict(zip(tab_names, st.tabs(tab_names)))

    with tabs["Find bookings"]:
        _render_search(connection, user)
    if "New booking" in tabs:
        with tabs["New booking"]:
            _render_create(connection, user)
    with tabs["Sessions"]:
        _render_sessions(connection, user)
    with tabs[manage_tab]:
        _render_manage(connection, user)
