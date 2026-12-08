"""Timetabled sessions: places taken, places left and attendees (T2-03)."""

from datetime import date

import pandas as pd
import streamlit as st

from frontend.pages.booking_create_page import BookingCreatePage
from frontend.ui import Ui
from frontend.viewmodels.booking_view_model import BookingViewModel
from models.session_slot import SessionSlot
from models.user import User

_UPCOMING = "Upcoming"
_PAST = "Past and in progress"


class SessionsPage:
    @staticmethod
    def render_panel(api, user: User, slot: SessionSlot) -> None:
        """Capacity and attendees for one session. Students only see their own place (BR-02)."""
        day = date.fromisoformat(slot.session_date)
        st.markdown(
            f"**{slot.resource_name}** · {day:%a} {Ui.format_date(day)}, "
            f"{Ui.format_time(slot.start_time)}–{Ui.format_time(slot.end_time)}"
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

        places = BookingViewModel(api).session_places(user, slot.slot_id)
        if user.role == "Student":
            st.caption("Other attendees are private, so you can see your own place only.")
            if not places:
                Ui.note("You don't have a place in this session.", icon=":material/info:")
                return
        elif not places:
            Ui.note("Nobody has booked this session yet.", icon=":material/info:")
            return
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Booking ID": booking.booking_id,
                        "Attendee": f"{booking.attendee_name} ({booking.attendee_id})",
                        "Status": booking.status,
                        "Counts towards capacity": "Yes" if booking.is_active else "No (cancelled)",
                        "Booked by": booking.booked_by_name,
                    }
                    for booking in sorted(places, key=lambda b: (not b.is_active, b.booking_id))
                ]
            ),
            hide_index=True,
            width="stretch",
        )

    @staticmethod
    def render(api, user: User) -> None:
        Ui.page_header(
            "Sessions",
            "Timetabled sessions: places taken, places left and who is attending.",
            icon=":material/groups:",
        )
        view_model = BookingViewModel(api)
        when = st.radio(
            "Sessions to show", [_UPCOMING, _PAST], horizontal=True, key="sessions_when"
        )
        upcoming = view_model.upcoming_session_slots()
        if when == _UPCOMING:
            slots = upcoming
        else:
            upcoming_ids = {slot.slot_id for slot in upcoming}
            slots = [
                slot
                for slot in view_model.session_slots(end_date=date.today())
                if slot.slot_id not in upcoming_ids
            ][::-1]  # most recent first
        if not slots:
            Ui.note("There are no sessions to show.", icon=":material/info:")
            return

        by_id = {slot.slot_id: slot for slot in slots}
        session_names = list(dict.fromkeys(slot.resource_name for slot in slots))
        col1, col2 = st.columns(2)
        session_name = col1.selectbox("Session", session_names, key="sessions_resource")
        slot_id = col2.selectbox(
            "Date and time",
            [slot.slot_id for slot in slots if slot.resource_name == session_name],
            format_func=lambda sid: BookingCreatePage.slot_label(by_id[sid]),
            key="sessions_slot",
        )
        with st.container(border=True):
            SessionsPage.render_panel(api, user, by_id[slot_id])
