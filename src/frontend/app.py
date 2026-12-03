"""Streamlit entry point: ``PYTHONPATH=src streamlit run src/frontend/app.py``."""

from pathlib import Path

import streamlit as st

from models.user import User
from frontend.pages.analytics_page import AnalyticsPage
from frontend.pages.bookings_page import BookingsPage
from frontend.pages.booking_create_page import BookingCreatePage
from frontend.pages.booking_manage_page import BookingManagePage
from frontend.pages.booking_search_page import BookingSearchPage
from frontend.pages.home_page import HomePage
from frontend.pages.reports_page import ReportsPage
from frontend.pages.registration_page import RegistrationPage
from frontend.pages.sign_in_page import OIDC_ERROR_KEY, PENDING_KEY, SignInPage
from frontend.pages.retention_page import RetentionPage
from frontend.pages.resource_access_page import ResourceAccessPage
from frontend.pages.sessions_page import SessionsPage
from endpoints.endpoints import Endpoints
import config
from frontend.ui import APP_NAME, ICON, LOGO, ROLE_LABELS, Ui
from frontend.viewmodels.auth_view_model import AuthViewModel

_ROLE_LABELS = ROLE_LABELS
_SESSION_KEY = "user_id"
_SIDEBAR_NAVIGATION = (
    ("home", "Dashboard", ":material/space_dashboard:"),
    ("bookings", "Bookings", ":material/event:"),
    ("search", "Find bookings", ":material/search:"),
    ("create", "New booking", ":material/add_circle:"),
    ("sessions", "Sessions", ":material/groups:"),
    ("manage", "Manage booking", ":material/edit_calendar:"),
    ("access_requests", "Request access", ":material/lock_open:"),
    ("analytics", "Analytics", ":material/insights:"),
    ("reports", "Reports", ":material/description:"),
    ("retention", "Data retention", ":material/inventory_2:"),
)


class App:
    @staticmethod
    @st.cache_resource
    def ensure_database(db_path: str, student_dataset_path: str) -> str:
        """Prepare the current schema and load the configured Warwick directory once."""
        Endpoints.ensure_database(Path(db_path), Path(student_dataset_path))
        return db_path

    @staticmethod
    def current_user(api) -> User | None:
        return AuthViewModel(api).current_user(st.session_state.get(_SESSION_KEY))

    @staticmethod
    def _sign_in(user: User) -> None:
        App._clear_booking_state()
        st.session_state.pop(PENDING_KEY, None)
        st.session_state[_SESSION_KEY] = user.user_id
        Ui.flash(f"Welcome, {user.display_name}. You are signed in as {_ROLE_LABELS[user.role]}.")
        st.rerun()

    @staticmethod
    def _clear_booking_state() -> None:
        Ui.clear_booking_navigation_state()

    @staticmethod
    def _oidc_logged_in() -> bool:
        try:
            return bool(st.user.get("is_logged_in", False))
        except Exception:
            return False

    @staticmethod
    def _handle_email_link(api) -> None:
        """Finish sign-in from an emailed one-time link (``?auth_token=``)."""
        token = st.query_params.get("auth_token")
        if not token:
            return
        del st.query_params["auth_token"]
        try:
            user = AuthViewModel(api).sign_in_with_link(token)
        except (AuthViewModel.ChallengeError, AuthViewModel.SignInError) as error:
            Ui.flash(str(error), "error")
            return
        App._sign_in(user)

    @staticmethod
    def _handle_oidc_return(api) -> None:
        """After Google/Microsoft: directory check, then map to an account (once)."""
        if st.session_state.get(_SESSION_KEY) is not None or not App._oidc_logged_in():
            return
        if st.session_state.get(OIDC_ERROR_KEY):
            return
        try:
            user = AuthViewModel(api).sign_in_with_identity(dict(st.user))
        except AuthViewModel.SignInError as error:
            st.session_state[OIDC_ERROR_KEY] = str(error)
            return
        App._sign_in(user)

    @staticmethod
    def _log_out() -> None:
        for key in (_SESSION_KEY, PENDING_KEY, OIDC_ERROR_KEY):
            st.session_state.pop(key, None)
        App._clear_booking_state()
        Ui.flash("You have logged out.", "info")
        if App._oidc_logged_in():
            st.logout()
        st.rerun()

    @staticmethod
    def _public_navigation_pages(api) -> dict[str, object]:
        pages: dict[str, object] = {}
        pages["sign_in"] = st.Page(
            lambda: SignInPage.render(api, pages, App._sign_in),
            title="Sign in",
            icon=":material/login:",
            url_path="sign-in",
            default=True,
        )
        pages["create_account"] = st.Page(
            lambda: RegistrationPage.render(api, pages, App._sign_in),
            title="Create account",
            icon=":material/person_add:",
            url_path="create-account",
        )
        return pages

    @staticmethod
    def render_account_sidebar(
        user: User, pages: dict[str, object], current: object | None = None
    ) -> None:
        with st.sidebar:
            access = AuthViewModel.access_for(user)
            for key, label, icon in _SIDEBAR_NAVIGATION:
                if key not in pages:
                    continue
                if key == "manage" and user.role == "Manager":
                    label = "Booking details"
                if key == "access_requests" and access.can_review_special_resource_access:
                    label = "Review access requests"
                active = current is not None and pages[key] == current
                if st.button(
                    label,
                    key=f"sidebar_{key}",
                    icon=icon,
                    type="primary" if active else "tertiary",
                    width="stretch",
                    on_click=Ui.clear_booking_navigation_state,
                ):
                    st.switch_page(pages[key])
            st.divider()
            Ui.user_card(user)
            Ui.render_time_preference()
            if st.button("Log out", icon=":material/logout:", width="stretch"):
                App._log_out()
            st.caption("Prototype · synthetic data")

    @staticmethod
    def _navigation_pages(api, user: User) -> dict[str, object]:
        access = AuthViewModel.access_for(user)
        pages = {
            "home": st.Page(
                lambda: HomePage.render(api, user),
                title="Dashboard",
                icon=":material/space_dashboard:",
                url_path="home",
                default=True,
            ),
            "bookings": st.Page(
                lambda: BookingsPage.render(user),
                title="Bookings",
                icon=":material/event:",
                url_path="bookings",
            ),
            "search": st.Page(
                lambda: BookingSearchPage.render(api, user),
                title="Find bookings",
                icon=":material/search:",
                url_path="find-bookings",
            ),
        }
        if access.can_create_booking:
            pages["create"] = st.Page(
                lambda: BookingCreatePage.render(api, user),
                title="New booking",
                icon=":material/add_circle:",
                url_path="new-booking",
            )
        if (
            access.can_request_special_resource_access
            or access.can_review_special_resource_access
        ):
            access_title = (
                "Request access"
                if access.can_request_special_resource_access
                else "Review access requests"
            )
            pages["access_requests"] = st.Page(
                lambda: ResourceAccessPage.render(api, user),
                title=access_title,
                icon=":material/lock_open:",
                url_path="access-requests",
            )
        pages["sessions"] = st.Page(
            lambda: SessionsPage.render(api, user),
            title="Sessions",
            icon=":material/groups:",
            url_path="sessions",
        )
        pages["manage"] = st.Page(
            lambda: BookingManagePage.render(api, user),
            title="Booking details" if user.role == "Manager" else "Manage booking",
            icon=":material/edit_calendar:",
            url_path="booking-details" if user.role == "Manager" else "manage-booking",
        )
        if access.can_view_analytics:
            pages["analytics"] = st.Page(
                lambda: AnalyticsPage.render(api, user),
                title="Analytics",
                icon=":material/insights:",
                url_path="analytics",
            )
        if access.can_export:
            pages["reports"] = st.Page(
                lambda: ReportsPage.render(api, user),
                title="Reports",
                icon=":material/description:",
                url_path="reports",
            )
        if access.can_view_retention:
            pages["retention"] = st.Page(
                lambda: RetentionPage.render(api, user),
                title="Data retention",
                icon=":material/inventory_2:",
                url_path="data-retention",
            )
        return pages

    @staticmethod
    def run() -> None:
        st.set_page_config(
            page_title=APP_NAME,
            page_icon=str(ICON),
            layout="wide",
            initial_sidebar_state="expanded",
        )
        Ui.inject_styles()
        db_path = App.ensure_database(
            str(config.DB_PATH),
            str(config.WARWICK_DATASET_PATH),
        )
        api = Endpoints(Path(db_path))
        try:
            App._handle_email_link(api)
            App._handle_oidc_return(api)
            user = App.current_user(api)
            if user is None:
                st.session_state.pop(_SESSION_KEY, None)
                pages = App._public_navigation_pages(api)
                st.session_state["_public_pages"] = pages
                st.navigation(list(pages.values()), position="hidden").run()
                return

            pages = App._navigation_pages(api, user)
            st.session_state["_pages"] = pages
            navigation = st.navigation(list(pages.values()), position="hidden")
            st.logo(str(LOGO), icon_image=str(ICON), size="large")
            App.render_account_sidebar(user, pages, navigation)
            navigation.run()
        finally:
            api.close()


if __name__ == "__main__":
    App.run()
