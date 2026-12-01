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
from frontend.pages.sign_in_page import SignInPage
from endpoints.endpoints import Endpoints
import config
from frontend.ui import Ui
from frontend.viewmodels.auth_view_model import AuthViewModel

_ROLE_LABELS = {
    "Student": "Student",
    "Staff": "Staff",
    "Manager": "Learning Resources Manager",
}


class App:
    @staticmethod
    @st.cache_resource
    def ensure_database(db_path: str, student_dataset_path: str) -> str:
        """Prepare schema v6 and load the configured Warwick directory once."""
        Endpoints.ensure_database(Path(db_path), Path(student_dataset_path))
        return db_path

    @staticmethod
    def current_user(api) -> User | None:
        code = st.session_state.get("institutional_id")
        return AuthViewModel(api).current_user(code)

    @staticmethod
    def _sign_in(user: User) -> None:
        App._clear_booking_state()
        st.session_state["institutional_id"] = user.institutional_id
        Ui.flash(f"Signed in as {user.display_name} ({_ROLE_LABELS[user.role]}).")
        st.rerun()

    @staticmethod
    def _clear_booking_state() -> None:
        Ui.clear_booking_navigation_state()

    @staticmethod
    def _public_navigation_pages(api) -> dict[str, object]:
        pages: dict[str, object] = {}
        pages["sign_in"] = st.Page(
            lambda: SignInPage.render(api, pages, App._sign_in),
            title="Sign in",
            icon="🔑",
            url_path="sign-in",
            default=True,
        )
        pages["create_account"] = st.Page(
            lambda: RegistrationPage.render(api, pages),
            title="Create account",
            icon="📝",
            url_path="create-account",
        )
        return pages

    @staticmethod
    def render_account_sidebar(user: User, pages: dict[str, object]) -> None:
        with st.sidebar:
            navigation = (
                ("home", "🏠 Home"),
                ("bookings", "📅 Bookings"),
                ("search", "🔎 Find bookings"),
                ("create", "➕ New booking"),
                ("manage", "🧾 Manage booking"),
                ("analytics", "📊 Analytics"),
                ("reports", "📄 Reports"),
            )
            for key, label in navigation:
                if key in pages and st.button(
                    label,
                    key=f"sidebar_{key}",
                    width="stretch",
                    on_click=Ui.clear_booking_navigation_state,
                ):
                    st.switch_page(pages[key])
            st.divider()
            st.success(
                f"Signed in as **{user.display_name}**  \n"
                f"{user.institutional_id} · {_ROLE_LABELS[user.role]}"
            )
            Ui.render_time_preference()
            if st.button("Switch account", icon="🔄", width="stretch"):
                st.session_state.pop("institutional_id", None)
                App._clear_booking_state()
                Ui.flash("Signed out. Choose another demo role or account.", "info")
                st.rerun()

    @staticmethod
    def _navigation_pages(api, user: User) -> dict[str, object]:
        access = AuthViewModel.access_for(user)
        pages = {
            "home": st.Page(
                lambda: HomePage.render(api, user),
                title="Home",
                icon="🏠",
                url_path="home",
                default=True,
            ),
            "bookings": st.Page(
                lambda: BookingsPage.render(user),
                title="Bookings",
                icon="📅",
                url_path="bookings",
            ),
            "search": st.Page(
                lambda: BookingSearchPage.render(api, user),
                title="Find bookings",
                icon="🔎",
                url_path="find-bookings",
            ),
        }
        if access.can_create_booking:
            pages["create"] = st.Page(
                lambda: BookingCreatePage.render(api, user),
                title="New booking",
                icon="➕",
                url_path="new-booking",
            )
        pages["manage"] = st.Page(
            lambda: BookingManagePage.render(api, user),
            title="Booking details" if user.role == "Manager" else "Manage booking",
            icon="🧾",
            url_path="booking-details" if user.role == "Manager" else "manage-booking",
        )
        if access.can_view_analytics:
            pages["analytics"] = st.Page(
                lambda: AnalyticsPage.render(api, user),
                title="Analytics",
                icon="📊",
                url_path="analytics",
            )
        if access.can_export:
            pages["reports"] = st.Page(
                lambda: ReportsPage.render(api, user),
                title="Reports",
                icon="📄",
                url_path="reports",
            )
        return pages

    @staticmethod
    def run() -> None:
        st.set_page_config(page_title="Learning-Resource Booking", page_icon="📚", layout="wide")
        db_path = App.ensure_database(
            str(config.DB_PATH),
            str(config.WARWICK_DATASET_PATH),
        )
        api = Endpoints(Path(db_path))
        try:
            user = App.current_user(api)
            if user is None:
                st.session_state.pop("institutional_id", None)
                pages = App._public_navigation_pages(api)
                st.session_state["_public_pages"] = pages
                st.navigation(list(pages.values()), position="hidden").run()
                return

            pages = App._navigation_pages(api, user)
            st.session_state["_pages"] = pages
            navigation = st.navigation(list(pages.values()), position="hidden")
            App.render_account_sidebar(user, pages)
            navigation.run()
        finally:
            api.close()


if __name__ == "__main__":
    App.run()
