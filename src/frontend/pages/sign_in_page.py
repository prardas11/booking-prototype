"""Student password sign-in and clearly labelled demo-account access."""

from collections.abc import Callable

import streamlit as st

from frontend.ui import Ui
from models.user import User
from frontend.viewmodels.auth_view_model import AuthViewModel


class SignInPage:
    @staticmethod
    def render(
        api,
        pages: dict[str, object],
        on_sign_in: Callable[[User], None],
    ) -> None:
        _, middle, _ = st.columns([1, 2, 1])
        with middle:
            Ui.page_header(
                "Sign in",
                "Sign in with your Warwick university ID and password.",
                icon="🔑",
            )
            Ui.show_flash()
            with st.form("warwick_sign_in"):
                institutional_id = st.text_input("Warwick university ID", max_chars=32)
                password = st.text_input("Password", type="password")
                submitted = st.form_submit_button(
                    "Sign in",
                    type="primary",
                    width="stretch",
                )
            if submitted:
                user = AuthViewModel(api).sign_in(institutional_id, password)
                if user is None:
                    st.error(AuthViewModel.invalid_sign_in_message(), icon="⚠️")
                else:
                    on_sign_in(user)

            st.page_link(
                pages["create_account"],
                label="Create account",
                icon="📝",
            )

            with st.expander("Demo accounts"):
                st.info(
                    "Demo accounts are synthetic seeded accounts, not real Warwick "
                    "directory accounts. They do not use passwords."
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
                ):
                    on_sign_in(chosen)
