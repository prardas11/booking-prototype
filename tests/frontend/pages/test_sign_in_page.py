"""Sign-in and registration screens through Streamlit's AppTest."""

import pytest
from unittest.mock import Mock

from conftest import STRONG_PASSWORD, emailed_code
from conftest import auth_page_app as _app
from conftest import widget_button as _button
from conftest import widget_input as _input
from features.auth.registration_service import RegistrationService
from frontend.pages import sign_in_page as sign_in_module
from frontend.pages.sign_in_page import OIDC_ERROR_KEY, SignInPage

def test_sign_in_page_shows_the_demo_panel_again(disk_db):
    app = _app("sign_in_page", "SignInPage", disk_db()).run()

    assert not app.exception
    assert [e.label for e in app.expander] == ["Demo accounts"]
    assert "Sign in to demo account STU000001" in [w.label for w in app.button]
    assert [w.label for w in app.text_input] == [
        "User ID",
        "Password",
        "Sign in with a specific ID",
    ]


def test_demo_account_button_signs_in(disk_db, users):
    app = _app("sign_in_page", "SignInPage", disk_db()).run()

    _button(app, "Sign in to demo account STU000001").click().run()

    assert app.session_state["signed_in_user_id"] == users["student"].user_id


def test_specific_registry_id_signs_in_without_password(add_person, disk_db):
    add_person(institutional_id="3000005", email="m5@example.org", role="Manager")
    app = _app("sign_in_page", "SignInPage", disk_db()).run()

    _input(app, "Sign in with a specific ID").set_value("3000005")
    _button(app, "Sign in with this ID").click().run()

    assert not app.exception
    assert "signed_in_user_id" in app.session_state


@pytest.mark.parametrize(
    "institutional_id, email, role",
    [("2234567", "pat.staff@example.org", "Staff"), ("3234567", "lee@example.org", "Manager")],
)
def test_staff_and_manager_sign_in_with_password_then_code(
    app_db, add_person, outbox, disk_db, institutional_id, email, role
):
    user = RegistrationService(app_db).register_account(institutional_id, email, STRONG_PASSWORD)
    app = _app("sign_in_page", "SignInPage", disk_db()).run()

    _input(app, "User ID").set_value(institutional_id)
    _input(app, "Password").set_value(STRONG_PASSWORD)
    _button(app, "Sign in").click().run()

    assert not app.exception
    assert "signed_in_user_id" not in app.session_state
    assert [w.label for w in app.text_input] == ["Email code"]

    _input(app, "Email code").set_value(emailed_code(outbox[-1]))
    _button(app, "Verify code").click().run()

    assert not app.exception
    assert app.session_state["signed_in_user_id"] == user.user_id


def test_inactive_staff_sees_the_directory_message(app_db, add_person, outbox, disk_db):
    RegistrationService(app_db).register_account("2234567", "pat@example.org", STRONG_PASSWORD)
    add_person(institutional_id="2234567", email="pat@example.org", role="Staff", active=False)
    app = _app("sign_in_page", "SignInPage", disk_db()).run()

    _input(app, "User ID").set_value("2234567")
    _input(app, "Password").set_value(STRONG_PASSWORD)
    _button(app, "Sign in").click().run()

    assert any("not an active" in e.value for e in app.error)
    assert outbox == []


def test_demo_id_cannot_sign_in(outbox, disk_db):
    app = _app("sign_in_page", "SignInPage", disk_db()).run()

    _input(app, "User ID").set_value("MGR000001")
    _input(app, "Password").set_value("anything-at-all")
    _button(app, "Sign in").click().run()

    assert app.error and "signed_in_user_id" not in app.session_state
    assert outbox == []


def test_invalid_code_can_be_resent_or_abandoned(
    app_db, outbox, disk_db
):
    RegistrationService(app_db).register_account(
        "2234567", "pat.staff@example.org", STRONG_PASSWORD
    )
    app = _app("sign_in_page", "SignInPage", disk_db()).run()
    _input(app, "User ID").set_value("2234567")
    _input(app, "Password").set_value(STRONG_PASSWORD)
    _button(app, "Sign in").click().run()

    valid_code = emailed_code(outbox[-1])
    wrong_code = f"{(int(valid_code) + 1) % 1_000_000:06d}"
    _input(app, "Email code").set_value(wrong_code)
    _button(app, "Verify code").click().run()
    assert any("code" in error.value.lower() for error in app.error)

    _button(app, "Send a new code").click().run()
    assert app.warning

    _button(app, "Start again").click().run()
    assert "Email code" not in [widget.label for widget in app.text_input]
    assert any(widget.label == "User ID" for widget in app.text_input)


def test_configured_providers_handles_unavailable_secrets(monkeypatch):
    unavailable = Mock()
    unavailable.get.side_effect = RuntimeError("secrets are unavailable")
    monkeypatch.setattr(sign_in_module.st, "secrets", unavailable)

    assert SignInPage.configured_providers() == []


def test_provider_buttons_can_clear_error_and_start_login(monkeypatch):
    state = {OIDC_ERROR_KEY: "account not eligible"}
    buttons = Mock(side_effect=[True, True])
    error = Mock()
    logout = Mock()
    login = Mock()
    monkeypatch.setattr(sign_in_module.st, "session_state", state)
    monkeypatch.setattr(sign_in_module.st, "button", buttons)
    monkeypatch.setattr(sign_in_module.st, "error", error)
    monkeypatch.setattr(sign_in_module.st, "logout", logout)
    monkeypatch.setattr(sign_in_module.st, "login", login)
    monkeypatch.setattr(sign_in_module.st, "caption", Mock())
    monkeypatch.setattr(SignInPage, "configured_providers", staticmethod(lambda: ["google"]))
    monkeypatch.setattr(
        sign_in_module.AuthViewModel,
        "provider_labels",
        staticmethod(lambda: {"google": "Google"}),
    )

    SignInPage.render_providers()

    assert OIDC_ERROR_KEY not in state
    error.assert_called_once_with("account not eligible", icon=":material/error:")
    logout.assert_called_once_with()
    login.assert_called_once_with("google")


def test_invalid_mock_registry_id_shows_sign_in_error(disk_db):
    app = _app("sign_in_page", "SignInPage", disk_db()).run()

    _input(app, "Sign in with a specific ID").set_value("9999999")
    _button(app, "Sign in with this ID").click().run()

    assert any("not in the registry" in error.value.lower() for error in app.error)
