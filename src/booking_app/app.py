"""Streamlit entry point: ``streamlit run src/booking_app/app.py``."""

from pathlib import Path

import streamlit as st

from booking_app import config, repositories, ui
from booking_app.db import get_connection, migrate_database
from booking_app.models import User
from booking_app.pages.analytics import render_analytics_page
from booking_app.pages.bookings import render_bookings_page
from booking_app.pages.booking_create import render_booking_create_page
from booking_app.pages.booking_manage import render_booking_manage_page
from booking_app.pages.booking_search import render_booking_search_page
from booking_app.pages.home import render_home_page
from booking_app.pages.reports import render_reports_page
from booking_app.pages.registration import render_registration_page
from booking_app.pages.sign_in import render_sign_in_page
from booking_app.seed import (
    generate_warwick_people_csv,
    load_warwick_people,
    seed_database,
)
from booking_app.viewmodels import auth_view_model

_ROLE_LABELS = {
    "Student": "Student",
    "Staff": "Staff",
    "Manager": "Learning Resources Manager",
}


@st.cache_resource
def ensure_database(db_path: str, student_dataset_path: str) -> str:
    """Prepare schema v6 and load the configured Warwick directory once."""
    path = Path(db_path)
    if not path.exists():
        seed_database(path)
    dataset_path = Path(student_dataset_path)
    if not dataset_path.exists():
        if dataset_path.resolve() != config.PROJECT_ROOT.joinpath(
            "data", "warwick_people.csv"
        ).resolve():
            raise FileNotFoundError(
                f"Configured Warwick directory dataset not found: {dataset_path}"
            )
        generate_warwick_people_csv(dataset_path)
    connection = get_connection(path)
    try:
        migrate_database(connection)
        if connection.execute("PRAGMA user_version").fetchone()[0] in (3, 4, 5):
            migrate_database(connection)
        if (
            repositories.count_warwick_people(connection) == 0
            or repositories.count_warwick_nonstudents(connection) == 0
        ):
            load_warwick_people(connection, dataset_path)
    finally:
        connection.close()
    return db_path


def current_user(connection) -> User | None:
    code = st.session_state.get("institutional_id")
    return auth_view_model.current_user(connection, code)


def _sign_in(user: User) -> None:
    _clear_booking_state()
    st.session_state["institutional_id"] = user.institutional_id
    ui.flash(f"Signed in as {user.display_name} ({_ROLE_LABELS[user.role]}).")
    st.rerun()


def _clear_booking_state() -> None:
    ui.clear_booking_navigation_state()


def _public_navigation_pages(connection) -> dict[str, object]:
    pages: dict[str, object] = {}
    pages["sign_in"] = st.Page(
        lambda: render_sign_in_page(connection, pages, _sign_in),
        title="Sign in",
        icon="🔑",
        url_path="sign-in",
        default=True,
    )
    pages["create_account"] = st.Page(
        lambda: render_registration_page(connection, pages),
        title="Create account",
        icon="📝",
        url_path="create-account",
    )
    return pages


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
                on_click=ui.clear_booking_navigation_state,
            ):
                st.switch_page(pages[key])
        st.divider()
        st.success(
            f"Signed in as **{user.display_name}**  \n"
            f"{user.institutional_id} · {_ROLE_LABELS[user.role]}"
        )
        ui.render_time_preference()
        if st.button("Switch account", icon="🔄", width="stretch"):
            st.session_state.pop("institutional_id", None)
            _clear_booking_state()
            ui.flash("Signed out. Choose another demo role or account.", "info")
            st.rerun()


def _navigation_pages(connection, user: User) -> dict[str, object]:
    access = auth_view_model.access_for(user)
    pages = {
        "home": st.Page(
            lambda: render_home_page(connection, user),
            title="Home",
            icon="🏠",
            url_path="home",
            default=True,
        ),
        "bookings": st.Page(
            lambda: render_bookings_page(user),
            title="Bookings",
            icon="📅",
            url_path="bookings",
        ),
        "search": st.Page(
            lambda: render_booking_search_page(connection, user),
            title="Find bookings",
            icon="🔎",
            url_path="find-bookings",
        ),
    }
    if access.can_create_booking:
        pages["create"] = st.Page(
            lambda: render_booking_create_page(connection, user),
            title="New booking",
            icon="➕",
            url_path="new-booking",
        )
    pages["manage"] = st.Page(
        lambda: render_booking_manage_page(connection, user),
        title="Booking details" if user.role == "Manager" else "Manage booking",
        icon="🧾",
        url_path="booking-details" if user.role == "Manager" else "manage-booking",
    )
    if access.can_view_analytics:
        pages["analytics"] = st.Page(
            lambda: render_analytics_page(connection, user),
            title="Analytics",
            icon="📊",
            url_path="analytics",
        )
    if access.can_export:
        pages["reports"] = st.Page(
            lambda: render_reports_page(connection, user),
            title="Reports",
            icon="📄",
            url_path="reports",
        )
    return pages


def run_app() -> None:
    st.set_page_config(page_title="Learning-Resource Booking", page_icon="📚", layout="wide")
    db_path = ensure_database(
        str(config.DB_PATH),
        str(config.WARWICK_DATASET_PATH),
    )
    connection = get_connection(Path(db_path))
    try:
        user = current_user(connection)
        if user is None:
            st.session_state.pop("institutional_id", None)
            pages = _public_navigation_pages(connection)
            st.session_state["_public_pages"] = pages
            st.navigation(list(pages.values()), position="hidden").run()
            return

        pages = _navigation_pages(connection, user)
        st.session_state["_pages"] = pages
        navigation = st.navigation(list(pages.values()), position="hidden")
        render_account_sidebar(user, pages)
        navigation.run()
    finally:
        connection.close()


if __name__ == "__main__":
    run_app()
