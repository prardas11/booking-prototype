"""Student password sign-in and clearly labelled demo-account access."""

from collections.abc import Callable

import streamlit as st

from frontend.ui import APP_NAME, LOGO, Ui
from models.user import User
from frontend.viewmodels.auth_view_model import AuthViewModel


class SignInPage:
    @staticmethod
    def render(
        api,
        pages: dict[str, object],
        on_sign_in: Callable[[User], None],
    ) -> None:
        st.html('<div style="height: 1.5rem"></div>')
        left, right = st.columns([1.15, 1], gap="large", vertical_alignment="center")
        with left:
            Ui.product_panel(
                APP_NAME,
                "One place to find and book the spaces, equipment and support sessions "
                "students and staff need, with live availability and clear reporting.",
            )
        with right:
            with st.container(border=True, key="auth_card"):
                st.image(str(LOGO), width=220)
                Ui.auth_header(
                    "Welcome back",
                    "Enter your user ID and password to access your bookings.",
                )
                Ui.show_flash()
                with st.form("warwick_sign_in", border=False):
                    institutional_id = st.text_input(
                        "User ID", max_chars=32, placeholder="Enter your user ID"
                    )
                    password = st.text_input(
                        "Password", type="password", placeholder="Enter your password"
                    )
                    submitted = st.form_submit_button(
                        "Sign in",
                        type="primary",
                        width="stretch",
                        icon=":material/login:",
                    )
                if submitted:
                    user = AuthViewModel(api).sign_in(institutional_id, password)
                    if user is None:
                        st.error(
                            AuthViewModel.invalid_sign_in_message(),
                            icon=":material/error:",
                        )
                    else:
                        on_sign_in(user)

                st.page_link(
                    pages["create_account"],
                    label="New here? Create an account",
                    icon=":material/person_add:",
                )

            with st.expander("Demo accounts", icon=":material/science:"):
                st.info(
                    "Demo accounts are synthetic seeded accounts, not real Warwick "
                    "directory accounts. They do not use passwords.",
                    icon=":material/info:",
                )
                demo_users = AuthViewModel(api).demo_accounts()
                role = st.radio(
                    "Choose a demo role",
                    ["Student", "Staff", "Manager"],
                    horizontal=True,
                    key="demo_sign_in_role",
                )
                options = [user for user in demo_users if user.role == role]
                chosen = st.selectbox(
                    "Synthetic demo account",
                    options,
                    format_func=lambda user: (
                        f"DEMO · {user.display_name} (demo ID: {user.institutional_id})"
                    ),
                )
                if st.button(
                    f"Sign in to demo account {chosen.institutional_id}",
                    type="secondary",
                    width="stretch",
                    icon=":material/arrow_forward:",
                ):
                    on_sign_in(chosen)
            st.caption(":material/lock: Prototype: demo accounts use synthetic data only.")
