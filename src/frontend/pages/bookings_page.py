"""Booking Center landing page with links to dedicated booking screens."""

import streamlit as st

from frontend.ui import Ui
from models.user import User
from frontend.viewmodels.auth_view_model import AuthViewModel


class BookingsPage:
    @staticmethod
    def render(user: User) -> None:
        Ui.page_header(
            "Bookings",
            "Search, create, and manage bookings from separate focused screens.",
            icon=":material/event:",
        )
        pages = st.session_state["_pages"]
        actions = [
            ("search", "Find bookings", "Filter and open matching bookings.", ":material/search:"),
        ]
        if AuthViewModel.access_for(user).can_create_booking:
            actions.append(("create", "New booking", "Reserve an available resource.", ":material/add_circle:"))
        access = AuthViewModel.access_for(user)
        if access.can_request_special_resource_access:
            actions.append(
                (
                    "access_requests",
                    "Request lab access",
                    "Check restricted labs and track access requests.",
                    ":material/lock_open:",
                )
            )
        elif access.can_review_special_resource_access:
            actions.append(
                (
                    "access_requests",
                    "Review access requests",
                    "Approve or deny student requests for restricted labs.",
                    ":material/approval:",
                )
            )
        actions.append(
            ("sessions", "Sessions", "See places and attendees for timetabled sessions.", ":material/groups:")
        )
        actions.append(
            (
                "manage",
                "Booking details" if user.role == "Manager" else "Manage a booking",
                "Review bookings (read-only)."
                if user.role == "Manager"
                else "Review and update your bookings.",
                ":material/edit_calendar:",
            )
        )

        columns = st.columns(len(actions))
        for column, (key, title, description, icon) in zip(columns, actions):
            with column:
                with st.container(border=True):
                    st.markdown(f"### {icon} {title}")
                    st.caption(description)
                    if st.button(
                        f"Open {title}",
                        key=f"bookings_open_{key}",
                        icon=":material/arrow_forward:",
                        type="primary" if key == "create" else "secondary",
                        width="stretch",
                        on_click=Ui.clear_booking_navigation_state,
                    ):
                        st.switch_page(pages[key])
