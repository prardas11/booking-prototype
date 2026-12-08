"""AssistantPage: the chat UI drives the assistant and keeps one chat per user."""

import sqlite3

import config


def _assistant_app(app_db, tmp_path, monkeypatch, code="STU000001"):
    from streamlit.testing.v1 import AppTest

    db_path = tmp_path / "assistant-page.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    app_code = f"""
from pathlib import Path
from endpoints.endpoints import Endpoints
from features.auth.auth_service import AuthService
from frontend.pages.assistant_page import AssistantPage
api = Endpoints(Path({str(db_path)!r}))
user = AuthService(api._connection).find_user({code!r})
AssistantPage.render(api, user)
api.close()
"""
    return AppTest.from_string(app_code, default_timeout=20)


def test_greets_and_answers_a_typed_request(app_db, tmp_path, monkeypatch):
    app = _assistant_app(app_db, tmp_path, monkeypatch).run()
    assert not app.exception
    assert "Tell me what you need" in app.chat_message[0].markdown[0].value

    app.chat_input[0].set_value("show my upcoming bookings").run()

    assert not app.exception
    assert app.chat_message[-1].markdown[0].value.startswith("You have no upcoming bookings")


def test_suggestion_chip_sends_its_text(app_db, tmp_path, monkeypatch):
    app = _assistant_app(app_db, tmp_path, monkeypatch).run()
    chip = next(b for b in app.button if b.label == "Help")

    chip.click().run()

    assert not app.exception
    assert app.chat_message[-2].markdown[0].value == "Help"
    assert "Here's what I understand" in app.chat_message[-1].markdown[0].value


def test_new_chat_clears_the_history(app_db, tmp_path, monkeypatch):
    app = _assistant_app(app_db, tmp_path, monkeypatch).run()
    app.chat_input[0].set_value("help").run()
    assert len(app.chat_message) == 3

    next(b for b in app.button if b.label == "New chat").click().run()

    assert len(app.chat_message) == 1
