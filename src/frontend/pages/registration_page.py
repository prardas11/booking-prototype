"""Account registration for people in the university directory, with email verification."""

from collections.abc import Callable

import streamlit as st

from frontend.pages.sign_in_page import PENDING_KEY, SignInPage
from frontend.ui import APP_NAME, LOGO, Ui
from frontend.viewmodels.auth_view_model import AuthViewModel
from models.user import User


class RegistrationPage:
    @staticmethod
    def render(api, pages: dict[str, object], on_sign_in: Callable[[User], None]) -> None:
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
            pending = st.session_state.get(PENDING_KEY)
            if pending is not None and pending.purpose == "verify_email":
                SignInPage.render_code_step(api, pending, on_sign_in)
                return

            Ui.auth_header(
                "Create account",
                "New students, staff and managers are added to the university registry.",
            )
            Ui.show_flash()
            SignInPage.render_providers(caption="Or create an account with a password.")
            with st.form("warwick_registration", border=False):
                full_name = st.text_input("Full name", max_chars=80)
                email = st.text_input("Warwick email")
                password = st.text_input("Password", type="password", max_chars=256)
                institutional_id = st.text_input(
                    "Warwick university ID",
                    max_chars=32,
                    help="A new 7-digit ID: starting with 1 for a student, 2 for staff, "
                    "3 for a manager. Existing IDs and emails are refused.",
                )
                submitted = st.form_submit_button(
                    "Create account",
                    type="primary",
                    width="stretch",
                    icon=":material/person_add:",
                )
            if submitted:
                try:
                    pending = AuthViewModel(api).register_account(
                        institutional_id,
                        email,
                        password,
                        full_name,
                    )
                except (
                    AuthViewModel.RegistrationError,
                    AuthViewModel.SignInError,
                    AuthViewModel.ChallengeError,
                ) as error:
                    st.error(str(error), icon=":material/error:")
                else:
                    st.session_state[PENDING_KEY] = pending
                    st.rerun()

            st.page_link(
                pages["sign_in"],
                label="Return to sign in",
                icon=":material/arrow_back:",
            )
