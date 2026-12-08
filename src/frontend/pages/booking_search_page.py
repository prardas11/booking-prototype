"""Search and filter bookings with role-scoped results in a selectable table."""

import pandas as pd
import streamlit as st

from frontend.ui import Ui
from models.booking import BOOKING_STATUSES, Booking
from models.booking_requests import BookingFilters
from models.user import User
from frontend.viewmodels.auth_view_model import AuthViewModel
from frontend.viewmodels.booking_view_model import BookingViewModel

_RESULT_LIMIT = 500
_ANY = "Any"


class BookingSearchPage:
    @staticmethod
    def _results_table(
        bookings: list[Booking], user: User, unavailable: set[int] | frozenset = frozenset()
    ) -> pd.DataFrame:
        show_people = user.role != "Student"
        rows = []
        for booking in bookings:
            row = {
                "ID": booking.booking_id,
                "Date": Ui.format_date(booking.booking_date),
                "Time": f"{Ui.format_time(booking.start_time)}–{Ui.format_time(booking.end_time)}",
                "Resource": booking.resource_name,
                "Type": booking.resource_type,
                "Kind": "Session place" if booking.slot_id else "Individual",
                "Status": Ui.status_with_availability(
                    booking.status, booking.booking_id in unavailable
                ),
            }
            if show_people:
                row["For"] = f"{booking.attendee_name} ({booking.attendee_id})"
                row["Department"] = booking.department
            row["Created on"] = Ui.format_date(booking.created_at)
            rows.append(row)
        return pd.DataFrame(rows)

    @staticmethod
    def _open_booking(booking: Booking, user: User) -> None:
        can_update = AuthViewModel.booking_access_for(user, booking).can_update
        # Forget the row selection so returning to this page does not reopen the booking.
        st.session_state.pop("search_results_table", None)
        Ui.navigate_to_booking(
            booking.booking_id,
            mode="modify" if can_update else "view",
            tab=f"{Ui.booking_category(booking).title()} bookings",
        )

    @staticmethod
    def _render_bookings(
        bookings: list[Booking], user: User, unavailable: set[int] | frozenset = frozenset()
    ) -> None:
        if not bookings:
            Ui.note("No bookings match these filters.", icon=":material/search_off:")
            return
        head, hint = st.columns([1, 2], vertical_alignment="bottom")
        head.markdown(f"**{len(bookings):,} booking{'s' if len(bookings) != 1 else ''}**")
        hint.caption(
            ":material/touch_app: Click a booking to open it. "
            "Click a column heading to sort."
        )
        table = BookingSearchPage._results_table(bookings, user, unavailable)
        styled = table.style.map(Ui.status_cell_style, subset=["Status"])
        event = st.dataframe(
            styled,
            key="search_results_table",
            hide_index=True,
            width="stretch",
            height=min(38 + 35 * len(table), 640),
            on_select="rerun",
            selection_mode="single-cell",
            column_config={
                "ID": st.column_config.NumberColumn("ID", format="#%d", width="small"),
            },
        )
        cells = event.selection.cells if event is not None else []
        if cells:
            row, _column = cells[0]
            BookingSearchPage._open_booking(bookings[row], user)

    @staticmethod
    def render(api, user: User) -> None:
        Ui.page_header(
            "Find bookings",
            "Filter and browse matching bookings.",
            icon=":material/search:",
        )
        if user.role == "Student":
            Ui.note("Your results are limited to your own bookings.", icon=":material/lock:")

        access = AuthViewModel.access_for(user)
        resources = BookingViewModel(api).resources()
        resource_names = {resource.name: resource.resource_id for resource in resources}
        with st.container(border=True):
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
                        "Department", [_ANY, *BookingViewModel(api).departments()]
                    )
                    course = col7.selectbox("Course", [_ANY, *BookingViewModel(api).courses()])
                st.form_submit_button("Search", type="primary", icon=":material/search:")

        if start:
            st.caption(f"From: {Ui.format_date(start)}")
        if end:
            st.caption(f"To: {Ui.format_date(end)}")
        if start and end and end < start:
            st.error("The 'To date' must be on or after the 'From date'.", icon=":material/warning:")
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
        results = BookingViewModel(api).search_bookings(user, filters)
        if not results:
            Ui.note("No bookings match these filters.")
            return

        if len(results) > _RESULT_LIMIT:
            results = results[:_RESULT_LIMIT]
            st.caption(
                f"Showing the latest {_RESULT_LIMIT} matching bookings. Narrow the filters "
                "to see a specific record."
            )

        sort_by = Ui.sort_picker("search_bookings")
        results = Ui.sort_bookings(results, sort_by)

        actions = st.columns(2 if access.can_create_booking else 1)
        if actions[0].button(
            "Manage bookings" if user.role != "Manager" else "View booking details",
            key="search_manage_bookings",
            icon=":material/edit_calendar:",
            width="stretch",
            on_click=Ui.clear_booking_navigation_state,
        ):
            st.switch_page(st.session_state["_pages"]["manage"])
        if access.can_create_booking and actions[1].button(
            "New booking",
            key="search_new_booking",
            icon=":material/add_circle:",
            width="stretch",
            on_click=Ui.clear_booking_navigation_state,
        ):
            st.switch_page(st.session_state["_pages"]["create"])
        unavailable = set(BookingViewModel(api).unavailable_alerts_by_booking(user))
        BookingSearchPage._render_bookings(results, user, unavailable)
