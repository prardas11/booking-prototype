"""Search and filter bookings with role-scoped, clickable results."""

import streamlit as st

from booking_app import ui
from booking_app.models import BOOKING_STATUSES, Booking, BookingFilters, User
from booking_app.viewmodels import auth_view_model, booking_view_model

_RESULT_LIMIT = 500
_ANY = "Any"


def _booking_row_label(booking: Booking) -> str:
    return (
        f"{booking.resource_name} | {ui.format_date(booking.booking_date)} | "
        f"{ui.format_time(booking.start_time)}–{ui.format_time(booking.end_time)} | "
        f"{booking.status}"
    )


def _render_bookings(bookings: list[Booking], user: User) -> None:
    if not bookings:
        st.info("No bookings match these filters.")
        return
    for booking in bookings:
        if st.button(
            _booking_row_label(booking),
            key=f"search_booking_{booking.booking_id}",
            help=(
                "Click to modify this booking."
                if auth_view_model.booking_access_for(user, booking).can_update
                else "Click to view this booking."
            ),
            width="stretch",
        ):
            category = ui.booking_category(booking)
            ui.navigate_to_booking(
                booking.booking_id,
                mode=(
                    "modify"
                    if auth_view_model.booking_access_for(user, booking).can_update
                    else "view"
                ),
                tab=f"{category.title()} bookings",
            )
        st.caption(f"Created on {ui.format_date(booking.created_at)}")


def render_booking_search_page(connection, user: User) -> None:
    ui.page_header(
        "Find bookings",
        "Filter and browse matching bookings.",
        icon="🔎",
    )
    if user.role == "Student":
        st.info("Your results are limited to your own bookings.")

    access = auth_view_model.access_for(user)
    resources = booking_view_model.resources(connection)
    resource_names = {resource.name: resource.resource_id for resource in resources}
    with st.container(border=True):
        with st.form("search"):
            col1, col2, col3 = st.columns(3)
            booking_id = col1.number_input("🧾 Booking ID", min_value=1, step=1, value=None)
            start = col2.date_input("📅 From date", value=None, format="DD/MM/YYYY")
            end = col3.date_input("📅 To date", value=None, format="DD/MM/YYYY")
            col4, col5 = st.columns(2)
            resource = col4.selectbox("🏫 Resource", [_ANY, *resource_names])
            status = col5.selectbox("🏷️ Status", [_ANY, *BOOKING_STATUSES])
            department = course = _ANY
            if user.role != "Student":
                col6, col7 = st.columns(2)
                department = col6.selectbox(
                    "🏢 Department", [_ANY, *booking_view_model.departments(connection)]
                )
                course = col7.selectbox(
                    "📚 Course", [_ANY, *booking_view_model.courses(connection)]
                )
            st.form_submit_button("🔎 Search", type="primary")

    if start:
        st.caption(f"From: {ui.format_date(start)}")
    if end:
        st.caption(f"To: {ui.format_date(end)}")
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
    results = booking_view_model.search_bookings(connection, user, filters)
    if not results:
        st.info("No bookings match these filters.")
        return

    if len(results) > _RESULT_LIMIT:
        results = results[:_RESULT_LIMIT]
        st.caption(
            f"Showing the latest {_RESULT_LIMIT} matching bookings. Narrow the filters "
            "to see a specific record."
        )

    sort_by = ui.sort_picker("search_bookings")
    results = ui.sort_bookings(results, sort_by)

    actions = st.columns(2 if access.can_create_booking else 1)
    if actions[0].button(
        "EDIT bookings" if user.role != "Manager" else "View booking details",
        key="search_manage_bookings",
        width="stretch",
        on_click=ui.clear_booking_navigation_state,
    ):
        st.switch_page(st.session_state["_pages"]["manage"])
    if access.can_create_booking and actions[1].button(
        "New booking",
        key="search_new_booking",
        width="stretch",
        on_click=ui.clear_booking_navigation_state,
    ):
        st.switch_page(st.session_state["_pages"]["create"])
    _render_bookings(results, user)
