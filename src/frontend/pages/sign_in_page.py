"""Sign in: Google / Microsoft, user ID + password + emailed code, or mock login (demo / ID)."""

from collections.abc import Callable

import streamlit as st

from frontend.ui import APP_NAME, LOGO_LIGHT, Ui
from models.user import User
from frontend.viewmodels.auth_view_model import AuthViewModel

PENDING_KEY = "pending_sign_in"
OIDC_ERROR_KEY = "oidc_sign_in_error"
_STEP_ERRORS = (AuthViewModel.ChallengeError, AuthViewModel.SignInError)


class SignInPage:
    @staticmethod
    def configured_providers() -> list[str]:
        """Providers with a section under ``[auth]`` in ``.streamlit/secrets.toml``."""
        try:
            auth_section = st.secrets.get("auth", {})
        except Exception:  # no secrets.toml
            return []
        return [p for p in AuthViewModel.provider_labels() if p in auth_section]

    @staticmethod
    def render_code_step(api, pending, on_sign_in: Callable[[User], None]) -> None:
        """Second step, shared with registration: enter the emailed 6-digit code."""
        action = "sign in" if pending.purpose == "login" else "verify your email"
        Ui.auth_header(
            "Check your email",
            f"We sent a 6-digit code and a one-time link to {pending.email_hint}. "
            f"Enter the code to {action}, or open the link.",
        )
        Ui.show_flash()
        with st.form("email_code", border=False):
            code = st.text_input(
                "Email code",
                max_chars=8,
                autocomplete="one-time-code",
                placeholder="Enter the 6-digit code",
            )
            submitted = st.form_submit_button(
                "Verify code",
                type="primary",
                width="stretch",
                icon=":material/verified_user:",
            )
        if submitted:
            try:
                user = AuthViewModel(api).verify_code(pending.challenge_id, code)
            except _STEP_ERRORS as error:
                st.error(str(error), icon=":material/error:")
            else:
                st.session_state.pop(PENDING_KEY, None)
                on_sign_in(user)

        resend, restart = st.columns(2)
        if resend.button("Send a new code", icon=":material/refresh:", width="stretch"):
            try:
                st.session_state[PENDING_KEY] = AuthViewModel(api).resend_code(
                    pending.challenge_id
                )
            except _STEP_ERRORS as error:
                st.warning(str(error), icon=":material/schedule:")
            else:
                Ui.flash("A new code is on its way.", "info")
                st.rerun()
        if restart.button("Start again", icon=":material/arrow_back:", width="stretch"):
            st.session_state.pop(PENDING_KEY, None)
            st.rerun()

    @staticmethod
    def render_providers(caption: str = "Or sign in with your user ID and password.") -> None:
        providers = SignInPage.configured_providers()
        if not providers:
            return
        labels = AuthViewModel.provider_labels()
        error = st.session_state.get(OIDC_ERROR_KEY)
        if error:
            st.error(error, icon=":material/error:")
            if st.button("Use a different account", width="stretch"):
                st.session_state.pop(OIDC_ERROR_KEY, None)
                st.logout()
        for provider in providers:
            if st.button(
                f"Continue with {labels[provider]}",
                key=f"oidc_{provider}",
                icon=":material/account_circle:",
                width="stretch",
            ):
                st.session_state.pop(OIDC_ERROR_KEY, None)
                st.login(provider)
        st.caption(caption)

    @staticmethod
    def render(
        api,
        pages: dict[str, object],
        on_sign_in: Callable[[User], None],
    ) -> None:
        # Top-aligned: centring re-centres the product panel whenever the form column
        # grows (e.g. opening Demo accounts), which made the panel slide down the page.
        left, right = st.columns([1.15, 1], gap="large", vertical_alignment="top")
        with left:
            Ui.product_panel(
                APP_NAME,
                "One place to find and book the spaces, equipment and support sessions "
                "students and staff need, with live availability and clear reporting.",
            )
        with right:
            with st.container(border=True, key="auth_card"):
                st.image(str(LOGO_LIGHT), width=220)
                pending = st.session_state.get(PENDING_KEY)
                if pending is not None:
                    SignInPage.render_code_step(api, pending, on_sign_in)
                    return

                Ui.auth_header(
                    "Welcome back",
                    "Enter your user ID and password. We then email you a one-time code.",
                )
                Ui.show_flash()
                SignInPage.render_providers()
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
                    try:
                        pending = AuthViewModel(api).start_sign_in(institutional_id, password)
                    except _STEP_ERRORS as error:
                        st.error(str(error), icon=":material/error:")
                    else:
                        if pending is None:
                            st.error(
                                AuthViewModel.invalid_sign_in_message(),
                                icon=":material/error:",
                            )
                        else:
                            st.session_state[PENDING_KEY] = pending
                            st.rerun()

                st.page_link(
                    pages["create_account"],
                    label="New here? Create an account",
                    icon=":material/person_add:",
                )
            if AuthViewModel.mock_login_enabled():
                SignInPage._render_mock_login(api, on_sign_in)
            st.caption(":material/lock: Prototype: demo accounts use synthetic data only.")

    @staticmethod
    def _render_mock_login(api, on_sign_in: Callable[[User], None]) -> None:
        """Demo accounts (as before) plus mock login with any registry ID. No password."""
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
            if chosen is not None and st.button(
                f"Sign in to demo account {chosen.institutional_id}",
                type="secondary",
                width="stretch",
                icon=":material/arrow_forward:",
            ):
                on_sign_in(chosen)

            st.divider()
            with st.form("mock_id_sign_in", border=False):
                identifier = st.text_input(
                    "Sign in with a specific ID",
                    max_chars=32,
                    placeholder="e.g. 3000001 or STF000001",
                    help="Any registry ID (1… student, 2… staff, 3… manager) or demo ID. "
                    "The person must be active; the role comes from the registry.",
                )
                submitted = st.form_submit_button(
                    "Sign in with this ID", width="stretch", icon=":material/badge:"
                )
            if submitted:
                try:
                    user = AuthViewModel(api).mock_sign_in(identifier)
                except AuthViewModel.SignInError as error:
                    st.error(str(error), icon=":material/error:")
                else:
                    on_sign_in(user)
