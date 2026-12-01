"""Booking Center landing page with links to dedicated booking screens."""

import streamlit as st

from booking_app import ui
from booking_app.models import User
from booking_app.viewmodels import auth_view_model


def render_bookings_page(user: User) -> None:
    ui.page_header(
        "Bookings",
        "Search, create, and manage bookings from separate focused screens.",
        icon="📅",
    )
    pages = st.session_state["_pages"]
    actions = [
        ("search", "Find bookings", "Filter and open matching bookings.", "🔎"),
    ]
    if auth_view_model.access_for(user).can_create_booking:
        actions.append(
            ("create", "New booking", "Reserve an available resource.", "➕")
        )
    actions.append(
        (
            "manage",
            "Booking details" if user.role == "Manager" else "Manage a booking",
            "Review bookings (read-only)."
            if user.role == "Manager"
            else "Review and update your bookings.",
            "🧾",
        )
    )

    columns = st.columns(len(actions))
    for column, (key, title, description, icon) in zip(columns, actions):
        with column:
            with st.container(border=True):
                st.subheader(f"{icon} {title}")
                st.caption(description)
                if st.button(
                    f"Open {title}",
                    key=f"bookings_open_{key}",
                    width="stretch",
                    on_click=ui.clear_booking_navigation_state,
                ):
                    st.switch_page(pages[key])
