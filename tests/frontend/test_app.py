import runpy
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from pathlib import Path

import pytest

import endpoints.endpoints as endpoints_module
import frontend.app as app_module
from frontend.app import App
from frontend.pages.sign_in_page import OIDC_ERROR_KEY, PENDING_KEY


def test_student_navigation_excludes_manager_screens(app_db, users):
    pages = App._navigation_pages(app_db, users["student"])
    assert set(pages) == {
        "home", "assistant", "bookings", "search", "create", "sessions", "manage",
        "access_requests",
    }


def test_staff_navigation_excludes_manager_screens(app_db, users):
    pages = App._navigation_pages(app_db, users["staff"])
    assert set(pages) == {
        "home", "assistant", "bookings", "search", "create", "sessions", "manage",
        "access_requests", "availability",
    }


def test_manager_navigation_is_read_only_with_analytics_and_reports(app_db, users):
    pages = App._navigation_pages(app_db, users["manager"])
    assert set(pages) == {
        "home",
        "assistant",
        "bookings",
        "search",
        "sessions",
        "manage",
        "access_requests",
        "analytics",
        "reports",
        "retention",
    }


def _fake_connection():
    """Stands in for st.connection(...): ``with conn.session as s`` yields ``session``."""
    session = MagicMock(name="session")
    conn = MagicMock(name="conn")
    conn.session.__enter__.return_value = session
    return conn, session


def test_init_db_initialises_through_st_connection_and_commits(monkeypatch, tmp_path):
    conn, session = _fake_connection()
    init = Mock()
    monkeypatch.setattr(App, "db_connection", Mock(return_value=conn))
    monkeypatch.setattr(app_module.Endpoints, "init_db", init)
    App.init_db.clear()

    try:
        assert App.init_db("sqlite://", str(tmp_path / "people.csv")) == "sqlite://"
    finally:
        App.init_db.clear()

    init.assert_called_once_with(session, tmp_path / "people.csv")
    session.commit.assert_called_once_with()


def test_database_url_comes_from_connections_secrets(monkeypatch):
    monkeypatch.setattr(
        app_module.st, "secrets", {"connections": {"app_db": {"url": "sqlite:///x.db"}}}
    )
    assert App.database_url() == "sqlite:///x.db"

    monkeypatch.setattr(app_module.st, "secrets", {})
    assert App.database_url() == f"sqlite:///{app_module.config.DB_PATH}"


@pytest.mark.parametrize(
    ("secrets", "expected"),
    [({"ENV": "dev"}, True), ({"ENV": "prod"}, False), ({}, False)],
)
def test_dev_tools_are_gated_on_env_dev(monkeypatch, secrets, expected):
    monkeypatch.setattr(app_module.st, "secrets", secrets)
    assert App.is_dev() is expected


def test_purge_button_is_not_rendered_outside_dev(monkeypatch):
    monkeypatch.setattr(app_module.st, "secrets", {"ENV": "prod"})
    button = Mock()
    monkeypatch.setattr(app_module.st, "button", button)

    App.render_dev_tools(Mock())

    button.assert_not_called()


def test_current_user_resolves_session_id(monkeypatch, users):
    monkeypatch.setattr(app_module.st, "session_state", {"user_id": users["student"].user_id})
    resolve_user = Mock(return_value=users["student"])
    monkeypatch.setattr(app_module.AuthViewModel, "current_user", resolve_user)

    assert App.current_user(object()) == users["student"]

    resolve_user.assert_called_once_with(users["student"].user_id)


def test_sign_in_clears_pending_challenge_and_starts_session(monkeypatch, users):
    state = {PENDING_KEY: object()}
    clear_booking_state = Mock()
    flash = Mock()
    rerun = Mock()
    monkeypatch.setattr(app_module.st, "session_state", state)
    monkeypatch.setattr(App, "_clear_booking_state", clear_booking_state)
    monkeypatch.setattr(app_module.Ui, "flash", flash)
    monkeypatch.setattr(app_module.st, "rerun", rerun)

    App._sign_in(users["student"])

    assert state == {"user_id": users["student"].user_id}
    clear_booking_state.assert_called_once_with()
    flash.assert_called_once_with(
        f"Welcome, {users['student'].display_name}. You are signed in as Student."
    )
    rerun.assert_called_once_with()


def test_clear_booking_state_clears_navigation_state(monkeypatch):
    clear = Mock()
    monkeypatch.setattr(app_module.Ui, "clear_booking_navigation_state", clear)

    App._clear_booking_state()

    clear.assert_called_once_with()


def test_oidc_logged_in_handles_missing_streamlit_auth_context(monkeypatch):
    class UnavailableUser:
        def get(self, _key, _default=None):
            raise RuntimeError("no active Streamlit context")

    monkeypatch.setattr(app_module.st, "user", UnavailableUser())

    assert App._oidc_logged_in() is False


def test_handle_email_link_does_nothing_without_token(monkeypatch):
    sign_in_with_link = Mock()
    monkeypatch.setattr(app_module.st, "query_params", {})
    monkeypatch.setattr(app_module.AuthViewModel, "sign_in_with_link", sign_in_with_link)

    App._handle_email_link(object())

    sign_in_with_link.assert_not_called()


def test_handle_email_link_signs_in_and_removes_token(monkeypatch, users):
    query_params = {"auth_token": "one-time-token"}
    sign_in = Mock()
    monkeypatch.setattr(app_module.st, "query_params", query_params)
    monkeypatch.setattr(
        app_module.AuthViewModel, "sign_in_with_link", Mock(return_value=users["student"])
    )
    monkeypatch.setattr(App, "_sign_in", sign_in)

    App._handle_email_link(object())

    assert query_params == {}
    sign_in.assert_called_once_with(users["student"])


def test_handle_email_link_reports_invalid_link(monkeypatch):
    flash = Mock()

    def reject_link(_self, _token):
        raise app_module.AuthViewModel.ChallengeError("link expired")

    monkeypatch.setattr(app_module.st, "query_params", {"auth_token": "expired-token"})
    monkeypatch.setattr(app_module.AuthViewModel, "sign_in_with_link", reject_link)
    monkeypatch.setattr(app_module.Ui, "flash", flash)

    App._handle_email_link(object())

    flash.assert_called_once_with("link expired", "error")


def test_handle_oidc_return_skips_existing_session(monkeypatch):
    state = {"user_id": 42}
    sign_in_with_identity = Mock()
    monkeypatch.setattr(app_module.st, "session_state", state)
    monkeypatch.setattr(app_module.AuthViewModel, "sign_in_with_identity", sign_in_with_identity)

    App._handle_oidc_return(object())

    sign_in_with_identity.assert_not_called()


def test_handle_oidc_return_skips_when_oidc_is_not_logged_in(monkeypatch):
    sign_in_with_identity = Mock()
    monkeypatch.setattr(app_module.st, "session_state", {})
    monkeypatch.setattr(app_module.st, "user", {"is_logged_in": False})
    monkeypatch.setattr(app_module.AuthViewModel, "sign_in_with_identity", sign_in_with_identity)

    App._handle_oidc_return(object())

    sign_in_with_identity.assert_not_called()


def test_handle_oidc_return_skips_after_previous_error(monkeypatch):
    sign_in_with_identity = Mock()
    monkeypatch.setattr(app_module.st, "session_state", {OIDC_ERROR_KEY: "not eligible"})
    monkeypatch.setattr(app_module.st, "user", {"is_logged_in": True, "email": "user@example.com"})
    monkeypatch.setattr(app_module.AuthViewModel, "sign_in_with_identity", sign_in_with_identity)

    App._handle_oidc_return(object())

    sign_in_with_identity.assert_not_called()


def test_handle_oidc_return_signs_in_with_identity(monkeypatch, users):
    sign_in = Mock()
    claims = {"is_logged_in": True, "email": "student@example.com"}
    monkeypatch.setattr(app_module.st, "session_state", {})
    monkeypatch.setattr(app_module.st, "user", claims)
    monkeypatch.setattr(
        app_module.AuthViewModel, "sign_in_with_identity", Mock(return_value=users["student"])
    )
    monkeypatch.setattr(App, "_sign_in", sign_in)

    App._handle_oidc_return(object())

    sign_in.assert_called_once_with(users["student"])


def test_handle_oidc_return_stores_sign_in_error(monkeypatch):
    state = {}

    def reject_identity(_self, _claims):
        raise app_module.AuthViewModel.SignInError("directory check failed")

    monkeypatch.setattr(app_module.st, "session_state", state)
    monkeypatch.setattr(app_module.st, "user", {"is_logged_in": True})
    monkeypatch.setattr(app_module.AuthViewModel, "sign_in_with_identity", reject_identity)

    App._handle_oidc_return(object())

    assert state[OIDC_ERROR_KEY] == "directory check failed"


@pytest.mark.parametrize("oidc_logged_in", [False, True])
def test_log_out_clears_auth_state_and_restarts(monkeypatch, oidc_logged_in):
    state = {"user_id": 7, PENDING_KEY: object(), OIDC_ERROR_KEY: "previous error"}
    clear_booking_state = Mock()
    flash = Mock()
    logout = Mock()
    rerun = Mock()
    monkeypatch.setattr(app_module.st, "session_state", state)
    monkeypatch.setattr(App, "_clear_booking_state", clear_booking_state)
    monkeypatch.setattr(App, "_oidc_logged_in", staticmethod(lambda: oidc_logged_in))
    monkeypatch.setattr(app_module.Ui, "flash", flash)
    monkeypatch.setattr(app_module.st, "logout", logout)
    monkeypatch.setattr(app_module.st, "rerun", rerun)

    App._log_out()

    assert state == {}
    clear_booking_state.assert_called_once_with()
    flash.assert_called_once_with("You have logged out.", "info")
    assert logout.call_count == int(oidc_logged_in)
    rerun.assert_called_once_with()


def test_public_navigation_pages_create_landing_sign_in_and_registration_pages(monkeypatch):
    page_factory = Mock(side_effect=lambda render, **options: (render, options))
    landing_render = Mock()
    sign_in_render = Mock()
    registration_render = Mock()
    monkeypatch.setattr(app_module.st, "Page", page_factory)
    monkeypatch.setattr(app_module.LandingPage, "render", landing_render)
    monkeypatch.setattr(app_module.SignInPage, "render", sign_in_render)
    monkeypatch.setattr(app_module.RegistrationPage, "render", registration_render)

    pages = App._public_navigation_pages(object())

    assert set(pages) == {"landing", "sign_in", "create_account"}
    assert [options["title"] for _, options in pages.values()] == [
        "Welcome",
        "Sign in",
        "Create account",
    ]
    assert [options.get("default", False) for _, options in pages.values()] == [
        True,
        False,
        False,
    ]
    for render, _options in pages.values():
        render()
    landing_render.assert_called_once()
    sign_in_render.assert_called_once()
    registration_render.assert_called_once()


def test_navigation_page_callbacks_render_for_each_student_page(monkeypatch, app_db, users):
    page_factory = Mock(side_effect=lambda render, **options: SimpleNamespace(
        render_page=render, **options
    ))
    monkeypatch.setattr(app_module.st, "Page", page_factory)
    page_classes = (
        app_module.HomePage,
        app_module.AssistantPage,
        app_module.BookingsPage,
        app_module.BookingSearchPage,
        app_module.BookingCreatePage,
        app_module.SessionsPage,
        app_module.BookingManagePage,
        app_module.ResourceAccessPage,
    )
    renders = []
    for page_class in page_classes:
        render = Mock()
        monkeypatch.setattr(page_class, "render", render)
        renders.append(render)

    pages = App._navigation_pages(app_db, users["student"])
    for page in pages.values():
        page.render_page()

    for render in renders:
        render.assert_called_once()


def test_navigation_omits_access_page_when_user_has_no_access_capabilities(
    monkeypatch, users
):
    access = SimpleNamespace(
        can_create_booking=False,
        can_request_special_resource_access=False,
        can_review_special_resource_access=False,
        can_view_analytics=False,
        can_export=False,
        can_view_retention=False,
        can_manage_availability=False,
    )
    monkeypatch.setattr(
        app_module.AuthViewModel, "access_for", Mock(return_value=access)
    )

    pages = App._navigation_pages(object(), users["manager"])

    assert "create" not in pages
    assert "access_requests" not in pages
    assert "analytics" not in pages
    assert "reports" not in pages
    assert "retention" not in pages


def test_render_account_sidebar_uses_manager_labels_and_opens_selected_page(
    monkeypatch, users
):
    pages = {
        "home": object(),
        "bookings": object(),
        "manage": object(),
        "access_requests": object(),
    }
    links = []
    containers = []
    groups = []
    sidebar = MagicMock()
    monkeypatch.setattr(app_module.st, "sidebar", sidebar)
    monkeypatch.setattr(app_module.st, "query_params", {})

    def container(key):
        containers.append(key)
        return MagicMock()

    monkeypatch.setattr(app_module.st, "container", container)
    monkeypatch.setattr(
        app_module.st, "page_link", lambda page, **options: links.append((page, options))
    )
    monkeypatch.setattr(app_module.st, "button", Mock(return_value=False))
    monkeypatch.setattr(app_module.st, "dataframe", Mock())
    monkeypatch.setattr(app_module.st, "tabs", Mock())
    monkeypatch.setattr(app_module.st, "caption", Mock())
    monkeypatch.setattr(app_module.Ui, "sidebar_profile", Mock())
    monkeypatch.setattr(app_module.Ui, "sidebar_group", groups.append)
    monkeypatch.setattr(app_module.Ui, "render_time_preference", Mock())

    App.render_account_sidebar(users["manager"], pages, pages["home"])

    assert [options["label"] for _, options in links] == [
        "Dashboard",
        "All bookings",
        "Booking details",
        "Review access requests",
    ]
    assert [page for page, _ in links] == [
        pages["home"], pages["bookings"], pages["manage"], pages["access_requests"]
    ]
    assert groups == ["Overview", "Bookings", "Access & insight"]
    # The current page is marked active; every link carries the sidebar marker.
    assert "nav_home_on" in containers and "nav_manage" in containers
    assert all(options["query_params"] == {"nav": "1"} for _, options in links)
    # Managers cannot create bookings, so there is no "New booking" action.
    assert not any(key.startswith("navcta") for key in containers)


def test_sidebar_link_resets_leftover_booking_state(monkeypatch):
    params = {"nav": "1"}
    clear = Mock()
    monkeypatch.setattr(app_module.st, "query_params", params)
    monkeypatch.setattr(app_module.Ui, "clear_booking_navigation_state", clear)

    App._reset_after_sidebar_navigation()
    App._reset_after_sidebar_navigation()  # app-driven switch_page: no marker, no reset

    clear.assert_called_once_with()
    assert params == {}


def test_render_account_sidebar_logs_out_when_button_is_clicked(monkeypatch, users):
    sidebar = Mock()
    sidebar.__enter__ = Mock(return_value=sidebar)
    sidebar.__exit__ = Mock(return_value=False)
    logout = Mock()
    monkeypatch.setattr(app_module.st, "sidebar", sidebar)
    monkeypatch.setattr(app_module.st, "button", Mock(return_value=True))
    monkeypatch.setattr(App, "_log_out", logout)

    App.render_account_sidebar(users["student"], {})

    logout.assert_called_once_with()


def _patch_app_run(monkeypatch, *, user, public_pages=None, private_pages=None):
    api = Mock()
    navigation = Mock()
    state = {}
    monkeypatch.setattr(app_module.st, "session_state", state)
    monkeypatch.setattr(app_module, "config", SimpleNamespace(
        DB_PATH="bookings.db", WARWICK_DATASET_PATH="people.csv"
    ))
    monkeypatch.setattr(app_module.st, "set_page_config", Mock())
    monkeypatch.setattr(app_module.Ui, "inject_styles", Mock())
    conn, session = _fake_connection()
    monkeypatch.setattr(App, "db_connection", Mock(return_value=conn))
    monkeypatch.setattr(App, "database_url", Mock(return_value="sqlite://"))
    monkeypatch.setattr(App, "init_db", Mock(return_value="sqlite://"))
    monkeypatch.setattr(App, "render_dev_tools", Mock())
    endpoint_factory = Mock(return_value=api)
    monkeypatch.setattr(app_module, "Endpoints", endpoint_factory)
    monkeypatch.setattr(App, "_handle_email_link", Mock())
    monkeypatch.setattr(App, "_handle_oidc_return", Mock())
    monkeypatch.setattr(App, "current_user", Mock(return_value=user))
    monkeypatch.setattr(app_module.st, "navigation", Mock(return_value=navigation))
    monkeypatch.setattr(app_module.st, "logo", Mock())
    if public_pages is not None:
        monkeypatch.setattr(App, "_public_navigation_pages", Mock(return_value=public_pages))
    if private_pages is not None:
        monkeypatch.setattr(App, "_navigation_pages", Mock(return_value=private_pages))
        monkeypatch.setattr(App, "render_account_sidebar", Mock())
    return api, navigation, state


def test_run_routes_signed_out_user_to_public_navigation(monkeypatch):
    pages = {"sign_in": object(), "create_account": object()}
    api, navigation, state = _patch_app_run(
        monkeypatch, user=None, public_pages=pages
    )

    App.run()

    assert state["_public_pages"] == pages
    assert "user_id" not in state
    app_module.st.set_page_config.assert_called_once_with(
        page_title=app_module.APP_NAME,
        page_icon=str(app_module.ICON),
        layout="wide",
        initial_sidebar_state="expanded",
    )
    app_module.Ui.inject_styles.assert_called_once_with()
    App.init_db.assert_called_once_with(
        "sqlite://", str(app_module.config.WARWICK_DATASET_PATH)
    )
    session = App.db_connection.return_value.session.__enter__.return_value
    app_module.Endpoints.assert_called_once_with(session=session)
    App.render_dev_tools.assert_called_once_with(App.db_connection.return_value)
    app_module.st.navigation.assert_called_once_with(list(pages.values()), position="hidden")
    navigation.run.assert_called_once_with()
    api.close.assert_called_once_with()


def test_run_routes_signed_in_user_to_private_navigation(monkeypatch, users):
    pages = {"home": object(), "reports": object()}
    api, navigation, state = _patch_app_run(
        monkeypatch, user=users["manager"], private_pages=pages
    )

    App.run()

    assert state["_pages"] == pages
    app_module.st.logo.assert_called_once()
    App.render_account_sidebar.assert_called_once_with(
        users["manager"], pages, navigation
    )
    navigation.run.assert_called_once_with()
    api.close.assert_called_once_with()


def test_run_closes_api_when_navigation_raises(monkeypatch):
    pages = {"sign_in": object()}
    api, navigation, _state = _patch_app_run(
        monkeypatch, user=None, public_pages=pages
    )
    navigation.run.side_effect = RuntimeError("navigation failed")

    with pytest.raises(RuntimeError, match="navigation failed"):
        App.run()

    api.close.assert_called_once_with()


def test_module_entrypoint_runs_app(monkeypatch, tmp_path):
    api = Mock()
    endpoint_factory = Mock(return_value=api)
    endpoint_factory.init_db = Mock()
    conn, session = _fake_connection()
    navigation = Mock()
    monkeypatch.setattr(endpoints_module, "Endpoints", endpoint_factory)
    monkeypatch.setattr(
        app_module.st, "secrets", {"connections": {"app_db": {"url": "sqlite://"}}}
    )
    monkeypatch.setattr(app_module.st, "connection", Mock(return_value=conn))
    monkeypatch.setattr(app_module.st, "session_state", {})
    monkeypatch.setattr(app_module.st, "query_params", {})
    monkeypatch.setattr(app_module.st, "user", {"is_logged_in": False})
    monkeypatch.setattr(app_module.st, "set_page_config", Mock())
    monkeypatch.setattr(app_module.st, "Page", Mock(return_value=object()))
    monkeypatch.setattr(app_module.st, "navigation", Mock(return_value=navigation))
    monkeypatch.setattr(app_module.Ui, "inject_styles", Mock())
    monkeypatch.setattr(
        app_module.AuthViewModel, "current_user", Mock(return_value=None)
    )

    runpy.run_path(app_module.__file__, run_name="__main__")

    app_module.st.connection.assert_called_with("app_db", type="sql", url="sqlite://")
    endpoint_factory.init_db.assert_called_once_with(
        session, Path(app_module.config.WARWICK_DATASET_PATH)
    )
    endpoint_factory.assert_called_once_with(session=session)
    navigation.run.assert_called_once_with()
    api.close.assert_called_once_with()
