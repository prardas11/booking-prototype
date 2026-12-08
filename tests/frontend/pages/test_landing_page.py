"""Landing page: product intro with buttons into sign-in and registration."""

from streamlit.testing.v1 import AppTest

_APP = """
from unittest import mock
import streamlit as st
from frontend.pages.landing_page import LandingPage
pages = {"sign_in": "sign-in", "create_account": "create-account"}
# Patched only while the page renders: AppTest shares the streamlit module with other tests.
with mock.patch.object(
    st, "switch_page", lambda page: st.session_state.__setitem__("switched_to", page)
):
    LandingPage.render(pages)
"""


def _app(state: dict | None = None) -> AppTest:
    app = AppTest.from_string(_APP, default_timeout=10)
    for key, value in (state or {}).items():
        app.session_state[key] = value
    return app


def _button(app, key):
    return next(b for b in app.button if b.key == key)


def test_landing_page_offers_sign_in_and_registration():
    app = _app().run()

    assert not app.exception
    assert [b.label for b in app.button] == [
        "Sign in",
        "Create account",
        "Sign in",
        "Create an account",
    ]


def test_landing_buttons_open_sign_in_and_registration():
    app = _app().run()
    _button(app, "lp_cta_sign_in").click().run()
    assert app.session_state["switched_to"] == "sign-in"

    _button(app, "lp_cta_register").click().run()
    assert app.session_state["switched_to"] == "create-account"


def test_landing_sends_a_pending_sign_in_back_to_the_code_step():
    app = _app({"pending_sign_in": object()}).run()

    assert app.session_state["switched_to"] == "sign-in"
