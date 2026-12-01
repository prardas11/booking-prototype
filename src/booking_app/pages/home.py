"""Role-aware home screen for the Learning-Resource Booking demo."""

from datetime import date

import streamlit as st

from booking_app import ui
from booking_app.models import User
from booking_app.viewmodels import auth_view_model, booking_view_model


def render_home_page(connection, user: User) -> None:
    ui.page_header(
        "Learning-Resource Booking",
        "A single place to manage learning-resource bookings and view demand.",
        icon="🏠",
    )
    ui.show_flash()

    with st.container(border=True):
        st.markdown(f"### Welcome, {user.display_name}")
        st.caption(f"{user.role} · {user.department}")
        if user.role in ("Student", "Staff"):
            upcoming = booking_view_model.home_bookings(
                connection, user, date.today()
            )

            st.subheader("📅 Your upcoming bookings")
            if upcoming:
                sort_by = ui.sort_picker("home_upcoming")
                for booking in ui.sort_bookings(upcoming, sort_by):
                    with st.container(border=True):
                        details, modify, cancel = st.columns([4, 1, 1])
                        details.markdown(
                            f"**#{booking.booking_id} · {booking.resource_name}**  \n"
                            f"{ui.format_date(booking.booking_date)} · "
                            f"{ui.format_time(booking.start_time)}–"
                            f"{ui.format_time(booking.end_time)}"
                        )
                        details.caption(
                            f"Created on {ui.format_date(booking.created_at)}"
                        )
                        access = auth_view_model.booking_access_for(user, booking)
                        if access.can_update and modify.button(
                            "EDIT",
                            key=f"home_modify_{booking.booking_id}",
                            help="Open this booking to modify it.",
                            width="stretch",
                        ):
                            ui.navigate_to_booking(
                                booking.booking_id,
                                mode="modify",
                                tab="Active bookings",
                            )
                        if access.can_cancel and cancel.button(
                            "🚫 Cancel",
                            key=f"home_cancel_{booking.booking_id}",
                            help="Open a confirmation before cancelling.",
                            width="stretch",
                        ):
                            ui.navigate_to_booking(
                                booking.booking_id,
                                mode="view",
                                tab="Active bookings",
                                confirm_cancel=True,
                            )
            else:
                st.info("No upcoming bookings yet.")
