import sqlite3
from datetime import date

import config
from features.retention.retention_service import RetentionService
from repositories.booking_repository import BookingRepository

_APP = """
from pathlib import Path
from endpoints.endpoints import Endpoints
from features.auth.auth_service import AuthService
from frontend.pages.retention_page import RetentionPage
api = Endpoints(Path({db_path!r}))
user = AuthService(api._connection).find_user({code!r})
RetentionPage.render(api, user)
"""


def _prepare(app_db, users, tmp_path, monkeypatch):
    BookingRepository(app_db).insert_booking(
        user_id=users["student"].user_id,
        resource_id=1,
        booking_date="2025-09-10",
        start_time="10:00",
        end_time="11:00",
        reason="Study",
        booking_code="100001",
    )
    app_db.commit()
    RetentionService(app_db).issue_notices(date(2026, 12, 1))
    db_path = tmp_path / "retention-page.db"
    with sqlite3.connect(db_path) as disk_connection:
        app_db.backup(disk_connection)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    return db_path


def _text(app):
    return " ".join(
        [*(e.value for e in app.markdown), *(e.value for e in app.error), *(e.value for e in app.caption)]
    )


def test_manager_sees_counts_but_no_buttons_or_people(app_db, users, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    db_path = _prepare(app_db, users, tmp_path, monkeypatch)
    app = AppTest.from_string(
        _APP.format(db_path=str(db_path), code="MGR000001"), default_timeout=10
    ).run()

    assert not app.exception
    assert len(app.button) == 0
    assert "retention_service" not in _text(app)  # no admin command note on the page
    for name in ("STU000001", "Synthetic Student 001"):
        assert name not in _text(app)


def test_other_roles_are_refused(app_db, users, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    db_path = _prepare(app_db, users, tmp_path, monkeypatch)
    for code in ("STU000001", "STF000001"):
        app = AppTest.from_string(
            _APP.format(db_path=str(db_path), code=code), default_timeout=10
        ).run()
        assert not app.exception
        assert "Learning Resources Manager only" in _text(app)
