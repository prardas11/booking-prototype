"""Search and filter bookings with role-scoped, clickable results."""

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
    def _booking_row_label(booking: Booking) -> str:
        return (
            f"{booking.resource_name} | {Ui.format_date(booking.booking_date)} | "
            f"{Ui.format_time(booking.start_time)}–{Ui.format_time(booking.end_time)} | "
            f"{booking.status}"
        )

    @staticmethod
    def _render_bookings(bookings: list[Booking], user: User) -> None:
        if not bookings:
            st.info("No bookings match these filters.")
            return
        for booking in bookings:
            if st.button(
                BookingSearchPage._booking_row_label(booking),
                key=f"search_booking_{booking.booking_id}",
                help=(
                    "Click to modify this booking."
                    if AuthViewModel.booking_access_for(user, booking).can_update
                    else "Click to view this booking."
                ),
                width="stretch",
            ):
                category = Ui.booking_category(booking)
                Ui.navigate_to_booking(
                    booking.booking_id,
                    mode=(
                        "modify"
                        if AuthViewModel.booking_access_for(user, booking).can_update
                        else "view"
                    ),
                    tab=f"{category.title()} bookings",
                )
            st.caption(f"Created on {Ui.format_date(booking.created_at)}")

    @staticmethod
    def render(api, user: User) -> None:
        Ui.page_header(
            "Find bookings",
            "Filter and browse matching bookings.",
            icon=":material/search:",
        )
        if user.role == "Student":
            st.info("Your results are limited to your own bookings.", icon=":material/lock:")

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
            st.info("No bookings match these filters.")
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
        BookingSearchPage._render_bookings(results, user)
