"""Warwick current-student account registration."""

import streamlit as st

from frontend.ui import APP_NAME, LOGO, Ui
from frontend.viewmodels.auth_view_model import AuthViewModel


class RegistrationPage:
    @staticmethod
    def render(api, pages: dict[str, object]) -> None:
        st.html('<div style="height: 1.5rem"></div>')
        left, right = st.columns([1.15, 1], gap="large", vertical_alignment="center")
        with left:
            Ui.product_panel(
                APP_NAME,
                "Create your account once, then book learning resources across the "
                "university in a few clicks.",
            )
        with right, st.container(border=True, key="auth_card"):
            st.image(str(LOGO), width=220)
            Ui.auth_header(
                "Create account",
                "Available to active Warwick students, staff and managers listed in the university directory.",
            )
            Ui.show_flash()
            with st.form("warwick_registration", border=False):
                email = st.text_input("Warwick email")
                password = st.text_input("Password", type="password", max_chars=256)
                institutional_id = st.text_input("Warwick university ID", max_chars=32)
                submitted = st.form_submit_button(
                    "Create account",
                    type="primary",
                    width="stretch",
                    icon=":material/person_add:",
                )
            if submitted:
                try:
                    AuthViewModel(api).register_account(
                        institutional_id,
                        email,
                        password,
                    )
                except AuthViewModel.RegistrationError as error:
                    st.error(str(error), icon=":material/error:")
                else:
                    st.success(
                        "Your account has been created. Sign in with your university ID and password.",
                        icon=":material/check_circle:",
                    )

            st.page_link(
                pages["sign_in"],
                label="Return to sign in",
                icon=":material/arrow_back:",
            )
