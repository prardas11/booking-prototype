"""Streamlit entry point: ``PYTHONPATH=src streamlit run src/frontend/app.py``."""

from pathlib import Path

import streamlit as st

from models.user import User
from frontend.pages.analytics_page import AnalyticsPage
from frontend.pages.assistant_page import AssistantPage
from frontend.pages.bookings_page import BookingsPage
from frontend.pages.booking_create_page import BookingCreatePage
from frontend.pages.booking_manage_page import BookingManagePage
from frontend.pages.booking_search_page import BookingSearchPage
from frontend.pages.home_page import HomePage
from frontend.pages.landing_page import LandingPage
from frontend.pages.reports_page import ReportsPage
from frontend.pages.resource_availability_page import ResourceAvailabilityPage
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
# st.connection name; its settings live in [connections.app_db] in .streamlit/secrets.toml.
_DB_CONNECTION = "app_db"
_PURGE_CONFIRM_WORD = "PURGE"
_PURGE_OPEN_KEY = "_dev_purge_open"
# Sidebar: "New booking" is a separate primary action; the rest is grouped.
_SIDEBAR_GROUPS = (
    ("Overview", (
        ("home", "Dashboard", ":material/space_dashboard:"),
        ("assistant", "Assistant", ":material/smart_toy:"),
    )),
    ("Bookings", (
        ("bookings", "My bookings", ":material/event:"),
        ("search", "Find bookings", ":material/search:"),
        ("sessions", "Sessions", ":material/groups:"),
        ("manage", "Manage booking", ":material/edit_calendar:"),
    )),
    ("Access & insight", (
        ("access_requests", "Request access", ":material/lock_open:"),
        ("availability", "Resource availability", ":material/event_busy:"),
        ("analytics", "Analytics", ":material/insights:"),
        ("reports", "Reports", ":material/description:"),
        ("retention", "Data retention", ":material/inventory_2:"),
    )),
)
# Sidebar links add ?nav=1 so the next run knows to reset per-page booking state
# (page links navigate in a single run and have no on_click).
_NAV_PARAM = "nav"


class App:
    @staticmethod
    def database_url() -> str:
        """``[connections.app_db] url`` from secrets; otherwise the local SQLite file."""
        try:
            return st.secrets["connections"][_DB_CONNECTION]["url"]
        except Exception:  # no secrets file, or no [connections.app_db] url
            return f"sqlite:///{config.DB_PATH}"

    @staticmethod
    def is_dev() -> bool:
        """Development tools (Purge Database) only when secrets say ENV = "dev"."""
        try:
            return st.secrets.get("ENV") == "dev"
        except Exception:
            return False

    @staticmethod
    def db_connection():
        """The shared SQLAlchemy connection to the app's SQLite file, via st.connection."""
        Path(config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        return st.connection(_DB_CONNECTION, type="sql", url=App.database_url())

    @staticmethod
    @st.cache_resource(show_spinner="Preparing the database…")
    def init_db(url: str, student_dataset_path: str) -> str:
        """Run once per server process: create missing tables, seed an empty database.

        Idempotent, so a fresh or purged database initialises itself on the next run.
        """
        conn = App.db_connection()
        with conn.session as session:
            Endpoints.init_db(session, Path(student_dataset_path))
            session.commit()
        return url

    @staticmethod
    def render_dev_tools(conn) -> None:
        if not App.is_dev():
            return
        with st.sidebar:
            st.divider()
            st.caption("Development database")
            if st.button(
                "Purge Database",
                key="dev_purge_database",
                icon=":material/delete_forever:",
                width="stretch",
            ):
                st.session_state[_PURGE_OPEN_KEY] = True
        if st.session_state.get(_PURGE_OPEN_KEY):
            App._purge_dialog(conn)

    @staticmethod
    def _close_purge_dialog() -> None:
        st.session_state.pop(_PURGE_OPEN_KEY, None)

    @staticmethod
    @st.dialog("Purge database", on_dismiss=lambda: App._close_purge_dialog())
    def _purge_dialog(conn) -> None:
        if not App.is_dev():  # checked again: never purge outside ENV = "dev"
            st.error("Purging is only available in the development environment.")
            return
        tables = conn.query(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name",
            ttl=0,
        )["name"].tolist()
        counts = conn.query(
            " UNION ALL ".join(
                f"SELECT '{table}' AS table_name, COUNT(*) AS row_count FROM \"{table}\""
                for table in tables
            ),
            ttl=0,
        ) if tables else None
        total = int(counts["row_count"].sum()) if counts is not None else 0
        st.warning(
            f"This permanently deletes all {total:,} rows in {len(tables)} tables of the "
            "development database. Tables are kept, and demo data is seeded again afterwards."
        )
        if counts is not None:
            with st.expander("Rows per table"):
                st.dataframe(counts, hide_index=True, width="stretch")
        confirm = st.text_input(f"Type {_PURGE_CONFIRM_WORD} to confirm")
        if st.button(
            "Delete all data",
            type="primary",
            disabled=confirm.strip() != _PURGE_CONFIRM_WORD,
        ):
            with conn.session as session:
                deleted = Endpoints.purge_database(session)
                session.commit()
            App._close_purge_dialog()
            st.cache_data.clear()
            App.init_db.clear()  # the next run re-initialises the empty database
            for key in (_SESSION_KEY, PENDING_KEY, OIDC_ERROR_KEY):
                st.session_state.pop(key, None)
            App._clear_booking_state()
            Ui.flash(f"Purged {deleted:,} rows. The database has been re-initialised.", "info")
            st.rerun()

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
        pages["landing"] = st.Page(
            lambda: LandingPage.render(pages),
            title="Welcome",
            icon=":material/home:",
            url_path="welcome",
            default=True,
        )
        pages["sign_in"] = st.Page(
            lambda: SignInPage.render(api, pages, App._sign_in),
            title="Sign in",
            icon=":material/login:",
            url_path="sign-in",
        )
        pages["create_account"] = st.Page(
            lambda: RegistrationPage.render(api, pages, App._sign_in),
            title="Create account",
            icon=":material/person_add:",
            url_path="create-account",
        )
        return pages

    @staticmethod
    def _is_current(page: object, current: object | None) -> bool:
        if current is None:
            return False
        path = getattr(page, "url_path", None)
        return page == current or (path is not None and path == getattr(current, "url_path", None))

    @staticmethod
    def _reset_after_sidebar_navigation() -> None:
        """A sidebar link was followed: drop leftover selections, as switching pages
        from the old sidebar buttons did."""
        if st.query_params.get(_NAV_PARAM):
            Ui.clear_booking_navigation_state()
            del st.query_params[_NAV_PARAM]

    @staticmethod
    def _sidebar_link(page: object, label: str, icon: str, key: str, active: bool) -> None:
        with st.container(key=f"{key}_on" if active else key):
            st.page_link(
                page, label=label, icon=icon, width="stretch", query_params={_NAV_PARAM: "1"}
            )

    @staticmethod
    def sidebar_labels(user: User, pages: dict[str, object]) -> list[tuple[str, list]]:
        """(group, [(key, label, icon)]) for the pages this user can open."""
        access = AuthViewModel.access_for(user)
        groups = []
        for group, items in _SIDEBAR_GROUPS:
            visible = []
            for key, label, icon in items:
                if key not in pages:
                    continue
                if key == "manage" and user.role == "Manager":
                    label = "Booking details"
                if key == "bookings" and user.role == "Manager":
                    label = "All bookings"
                if key == "access_requests" and access.can_review_special_resource_access:
                    label = "Review access requests"
                visible.append((key, label, icon))
            if visible:
                groups.append((group, visible))
        return groups

    @staticmethod
    def render_account_sidebar(
        user: User, pages: dict[str, object], current: object | None = None
    ) -> None:
        App._reset_after_sidebar_navigation()
        with st.sidebar:
            Ui.sidebar_profile(user)
            if "create" in pages:
                App._sidebar_link(
                    pages["create"], "New booking", ":material/add:", "navcta",
                    App._is_current(pages["create"], current),
                )
            for group, items in App.sidebar_labels(user, pages):
                Ui.sidebar_group(group)
                for key, label, icon in items:
                    App._sidebar_link(
                        pages[key], label, icon, f"nav_{key}", App._is_current(pages[key], current)
                    )
            # Load the table and tab components' code in the background, so the first
            # page that shows one opens without a pause. Hidden.
            with st.container(key="navwarm"):
                st.dataframe({"_": []}, height=40, hide_index=True)
                st.tabs(["·"])
            with st.container(key="navfoot"):
                Ui.render_time_preference()
                if st.button(
                    "Log out", key="navlogout", icon=":material/logout:", width="stretch"
                ):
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
            "assistant": st.Page(
                lambda: AssistantPage.render(api, user),
                title="Assistant",
                icon=":material/smart_toy:",
                url_path="assistant",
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
        if access.can_manage_availability:
            pages["availability"] = st.Page(
                lambda: ResourceAvailabilityPage.render(api, user),
                title="Resource availability",
                icon=":material/event_busy:",
                url_path="resource-availability",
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
        conn = App.db_connection()
        App.init_db(App.database_url(), str(config.WARWICK_DATASET_PATH))
        # Modal dialogs open their own unit of work on the same connection.
        Endpoints.use_sessions(lambda: conn.session)
        with conn.session as session:
            api = Endpoints(session=session)
            try:
                App._handle_email_link(api)
                App._handle_oidc_return(api)
                user = App.current_user(api)
                if user is None:
                    st.session_state.pop(_SESSION_KEY, None)
                    pages = App._public_navigation_pages(api)
                    st.session_state["_public_pages"] = pages
                    navigation = st.navigation(list(pages.values()), position="hidden")
                    if not App.is_dev():
                        # Signed out, the sidebar is empty; without this it stays open
                        # after logging out (its expanded state carries over).
                        Ui.hide_sidebar()
                    App.render_dev_tools(conn)
                    navigation.run()
                    return

                pages = App._navigation_pages(api, user)
                st.session_state["_pages"] = pages
                navigation = st.navigation(list(pages.values()), position="hidden")
                st.logo(str(LOGO), icon_image=str(ICON), size="large")
                App.render_account_sidebar(user, pages, navigation)
                App.render_dev_tools(conn)
                navigation.run()
            finally:
                api.close()


if __name__ == "__main__":
    App.run()
