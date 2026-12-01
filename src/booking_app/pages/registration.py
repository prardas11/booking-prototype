"""Warwick current-student account registration."""

import streamlit as st

from booking_app import ui
from booking_app.viewmodels import auth_view_model


def render_registration_page(connection, pages: dict[str, object]) -> None:
    _, middle, _ = st.columns([1, 2, 1])
    with middle:
        ui.page_header(
            "Create account",
            "Available to active Warwick students, staff and managers listed in the university directory.",
            icon="📝",
        )
        ui.show_flash()
        with st.form("warwick_registration"):
            email = st.text_input("Warwick email")
            password = st.text_input("Password", type="password", max_chars=256)
            institutional_id = st.text_input("Warwick university ID", max_chars=32)
            submitted = st.form_submit_button(
                "Create account",
                type="primary",
                width="stretch",
            )
        if submitted:
            try:
                auth_view_model.register_account(
                    connection,
                    institutional_id,
                    email,
                    password,
                )
            except auth_view_model.RegistrationError as error:
                st.error(str(error), icon="⚠️")
            else:
                st.success(
                    "Your account has been created. Sign in with your university ID and password."
                )

        st.page_link(
            pages["sign_in"],
            label="Return to sign in",
            icon="🔑",
        )
