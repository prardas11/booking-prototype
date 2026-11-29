"""Streamlit entry point: ``streamlit run src/booking_app/app.py``."""

from datetime import date
from pathlib import Path

import streamlit as st

from booking_app import auth, config, ui, validation
from booking_app.db import get_connection
from booking_app.models import BookingFilters, User
from booking_app.pages.analytics import render_analytics_page
from booking_app.pages.bookings import render_bookings_page
from booking_app.pages.reports import render_reports_page
from booking_app.seed import add_upcoming_session_slots, seed_database
from booking_app.services import reference_service, search_service

_ROLE_LABELS = {
    "Student": "Student",
    "Staff": "Staff",
    "Manager": "Learning Resources Manager",
}
_ROLE_PERMISSIONS = {
    "Student": [
        "Create bookings for yourself",
        "See, change and cancel your own bookings",
    ],
    "Staff": [
        "Create bookings for yourself or on behalf of a student",
        "See, change and cancel any booking, and record attendance",
        "Delete bookings that have been cancelled",
    ],
    "Manager": [
        "See any booking (read-only)",
        "View analytics: utilisation, busiest times, cancellations, trends",
        "View and export privacy-safe reports as CSV",
    ],
}


@st.cache_resource
def ensure_database(db_path: str) -> str:
    """Seed the synthetic dataset the first time the app starts.

    Every start also tops up the upcoming session slots, so there are always
    sessions to book whatever today's date is.
    """
    path = Path(db_path)
    if not path.exists():
        seed_database(path)
    connection = get_connection(path)
    try:
        add_upcoming_session_slots(connection)
    finally:
        connection.close()
    return db_path


def current_user(connection) -> User | None:
    code = st.session_state.get("institutional_id")
    return auth.authenticate(connection, code) if code else None


def _sign_in(user: User) -> None:
    st.session_state["institutional_id"] = user.institutional_id
    ui.flash(f"Signed in as {user.display_name} ({_ROLE_LABELS[user.role]}).")
    st.rerun()


def render_login_page(connection) -> None:
    """Simulated sign-in page: an institutional ID, or a demo account (no passwords)."""
    _, middle, _ = st.columns([1, 2, 1])
    with middle:
        st.title("📚 Sign in")
        st.markdown("Learning-Resource Booking")
        ui.show_flash()

        with st.form("sign_in"):
            code = st.text_input(
                "Institutional ID *",
                placeholder="e.g. STU000001",
                help="STU, STF or MGR followed by six digits.",
            )
            submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
        if submitted:
            error = validation.institutional_id_error(code)
            user = None if error else auth.authenticate(connection, code)
            if error:
                st.error(error, icon="⚠️")
            elif user is None:
                st.error(f"No account found for {code.strip().upper()}. Check the ID, "
                         "or choose a demo account below.", icon="⚠️")
            else:
                _sign_in(user)

        st.divider()
        st.markdown("**Or use a demo account**")
        users = reference_service.list_login_users(connection)
        role = st.radio("Role", list(_ROLE_LABELS), format_func=_ROLE_LABELS.get, horizontal=True)
        options = [u for u in users if u.role == role]
        chosen = st.selectbox(
            "Account", options, format_func=lambda u: f"{u.display_name} ({u.institutional_id})"
        )
        st.caption("A " + _ROLE_LABELS[role] + " can: " + "; ".join(p.lower() for p in _ROLE_PERMISSIONS[role]) + ".")
        if st.button(f"Sign in as {chosen.institutional_id}", width="stretch"):
            _sign_in(chosen)

        st.caption(
            "This prototype uses simulated sign-in with synthetic accounts: no passwords "
            "and no real student or staff data."
        )


def render_account_sidebar(user: User) -> None:
    with st.sidebar:
        st.success(f"Signed in as **{user.display_name}**  \n{user.institutional_id} · {_ROLE_LABELS[user.role]}")
        if st.button("Sign out", width="stretch"):
            st.session_state.pop("institutional_id", None)
            ui.flash("You have signed out.", "info")
            st.rerun()


def render_home_page(connection, user: User | None) -> None:
    st.title("Learning-Resource Booking")
    ui.show_flash()
    if user is None:
        st.markdown(
            "Book study rooms, computer labs, specialist equipment, academic support "
            "sessions and group-work spaces.\n\n"
            "**To start, choose a role and an account in the sidebar.** "
            "All accounts are synthetic."
        )
        cols = st.columns(3)
        for col, (role, perms) in zip(cols, _ROLE_PERMISSIONS.items()):
            col.markdown(f"**{_ROLE_LABELS[role]}**\n" + "\n".join(f"- {p}" for p in perms))
        return

    st.markdown(f"Welcome, **{user.display_name}** · {_ROLE_LABELS[user.role]} · {user.department}")
    st.markdown("**You can:**\n" + "\n".join(f"- {p}" for p in _ROLE_PERMISSIONS[user.role]))

    if user.role in ("Student", "Staff"):
        upcoming = search_service.search_bookings(
            connection, user, BookingFilters(start_date=date.today(), status="Booked")
        )
        if user.role == "Staff":
            upcoming = [b for b in upcoming if auth.owns(user, b)]
        st.subheader("Your upcoming bookings")
        if upcoming:
            st.dataframe(
                [
                    {"ID": b.booking_id, "Date": b.booking_date,
                     "Time": f"{b.start_time}–{b.end_time}", "Resource": b.resource_name,
                     "For": b.attendee_name}
                    for b in sorted(upcoming, key=lambda b: (b.booking_date, b.start_time))
                ],
                hide_index=True, width="stretch",
            )
        else:
            st.info("No upcoming bookings. Use **Bookings → New booking** to make one.")
        st.page_link(st.session_state["_pages"]["bookings"], label="Go to Bookings", icon="📅")
    else:
        st.page_link(st.session_state["_pages"]["analytics"], label="Open Analytics", icon="📊")
        st.page_link(st.session_state["_pages"]["reports"], label="Open Reports", icon="📄")


def run_app() -> None:
    st.set_page_config(page_title="Learning-Resource Booking", page_icon="📚", layout="wide")
    db_path = ensure_database(str(config.DB_PATH))
    connection = get_connection(Path(db_path))
    try:
        user = current_user(connection)
        if user is None:
            st.session_state.pop("institutional_id", None)
            st.navigation(
                [st.Page(lambda: render_login_page(connection), title="Sign in",
                         icon="🔑", url_path="sign-in", default=True)],
                position="hidden",
            ).run()
            return

        render_account_sidebar(user)
        pages = {
            "home": st.Page(lambda: render_home_page(connection, user), title="Home",
                            icon="🏠", url_path="home", default=True),
            "bookings": st.Page(lambda: render_bookings_page(connection, user),
                                title="Bookings", icon="📅", url_path="bookings"),
        }
        if auth.can_view_analytics(user):
            pages["analytics"] = st.Page(lambda: render_analytics_page(connection, user),
                                         title="Analytics", icon="📊", url_path="analytics")
        if auth.can_export(user):
            pages["reports"] = st.Page(lambda: render_reports_page(connection, user),
                                       title="Reports", icon="📄", url_path="reports")
        st.session_state["_pages"] = pages
        st.navigation(list(pages.values())).run()
    finally:
        connection.close()


if __name__ == "__main__":
    run_app()
