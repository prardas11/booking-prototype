"""Functional smoke tests: real user journeys on a freshly seeded database.

These run through the same ``Endpoints`` facade the UI uses, on a file database built
exactly as the app builds it on first start. They are the "does the product still work"
gate for every pull request (``pytest -m smoke``) and the local pre-commit hook.
"""

import re
import sqlite3
import subprocess
import sys
import threading
from datetime import date, timedelta
from pathlib import Path

import pytest

import config
from conftest import STRONG_PASSWORD, emailed_code
from endpoints.endpoints import Endpoints
from features.analytics.benchmark import Benchmark
from models.booking_requests import BookingInput, BookingUpdate
from models.date_range import DateRange
from models.errors import BookingError, PermissionDenied
from repositories.database import Database
from repositories.seeder import Seeder
from repositories.user_repository import UserRepository

pytestmark = pytest.mark.smoke


# ------------------------------------------------------------------ fixtures

DEMO_IDS = {
    "student": "STU000001",
    "other_student": "STU000002",
    "staff": "STF000001",
    "manager": "MGR000001",
}


@pytest.fixture(scope="session")
def seeded_files(tmp_path_factory) -> tuple[Path, Path]:
    """(database, directory CSV) prepared exactly as the app does on first start."""
    root = tmp_path_factory.mktemp("smoke")
    db_path = root / "bookings.db"
    people_path = root / "warwick_people.csv"
    Seeder.generate_warwick_people_csv(people_path)
    Endpoints.ensure_database(db_path, people_path)
    return db_path, people_path


@pytest.fixture
def db_path(seeded_files, tmp_path) -> Path:
    """A private copy of the seeded database for one test."""
    copy = tmp_path / "bookings.db"
    source = sqlite3.connect(seeded_files[0])
    target = sqlite3.connect(copy)
    try:
        source.backup(target)
    finally:
        source.close()
        target.close()
    return copy


@pytest.fixture
def api(db_path):
    with Endpoints(db_path) as endpoints:
        yield endpoints


@pytest.fixture
def people(db_path):
    connection = Database(db_path).connect()
    try:
        repository = UserRepository(connection)
        found = {
            name: repository.fetch_user_by_institutional_id(code)
            for name, code in DEMO_IDS.items()
        }
    finally:
        connection.close()
    missing = [name for name, user in found.items() if user is None]
    assert not missing, f"seeded demo accounts missing: {missing}"
    return found


def next_weekday(days_ahead: int = 10) -> date:
    day = date.today() + timedelta(days=days_ahead)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def free_study_room_slot(api: Endpoints, user, days_ahead: int = 10):
    """A (resource, date, start, end) the user may book and nobody holds yet."""
    day = next_weekday(days_ahead)
    for resource in api.bookable_resources(user, active_only=True):
        if resource.resource_type != "Study Room":
            continue
        busy = api.busy_intervals(resource.resource_id, day)
        for start in api.available_start_times(busy):
            ends = api.available_end_times(start, busy)
            if ends:
                return resource, day, start, ends[0]
    pytest.fail("No free study-room slot found in the seeded data.")

SRC = Path(__file__).resolve().parents[2] / "src"
SEMESTER = DateRange(date(2025, 9, 1), date(2025, 11, 30))
PERSONAL_DATA = re.compile(
    r"@|\b(?:STU|STF|MGR)\d{6}\b|\b\d{7}\b|Synthetic (?:Student|Staff|Manager)"
)


def _book(api, user, resource, day, start, end, **extra):
    return api.create_booking(
        user,
        BookingInput(
            resource_id=resource.resource_id,
            booking_date=day,
            start_time=start,
            end_time=end,
            reason="Smoke test",
            **extra,
        ),
    )


# ------------------------------------------------------------ booking journeys


def test_student_books_a_room_and_nobody_can_double_book_it(api, people):
    resource, day, start, end = free_study_room_slot(api, people["student"])

    booking = _book(api, people["student"], resource, day, start, end)

    assert booking.status == "Booked"
    assert re.fullmatch(r"\d{6}", booking.booking_code)
    with pytest.raises(BookingError):
        _book(api, people["other_student"], resource, day, start, end)
    assert api.get_booking(people["other_student"], booking.booking_id) is None
    assert api.get_booking(people["student"], booking.booking_id) is not None


def test_staff_can_change_cancel_and_delete_any_booking(api, people):
    resource, day, start, end = free_study_room_slot(api, people["student"])
    booking = _book(api, people["student"], resource, day, start, end)
    staff = people["staff"]

    updated = api.update_booking(staff, booking.booking_id, BookingUpdate(reason="Moved by staff"))
    cancelled = api.cancel_booking(staff, booking.booking_id)
    api.delete_booking(staff, booking.booking_id)

    assert updated.reason == "Moved by staff"
    assert cancelled.status == "Cancelled"
    assert api.get_booking(staff, booking.booking_id) is None
    # The cancelled slot is free again.
    assert _book(api, people["other_student"], resource, day, start, end).status == "Booked"


def test_staff_books_on_behalf_of_a_student(api, people):
    resource, day, start, end = free_study_room_slot(api, people["staff"])

    booking = _book(
        api, people["staff"], resource, day, start, end,
        booked_for_user_id=people["student"].user_id,
    )

    assert booking.booked_for_user_id == people["student"].user_id
    assert api.get_booking(people["student"], booking.booking_id) is not None


def test_students_cannot_touch_other_peoples_bookings(api, people):
    resource, day, start, end = free_study_room_slot(api, people["student"])
    booking = _book(api, people["student"], resource, day, start, end)

    with pytest.raises((BookingError, PermissionDenied)):
        api.cancel_booking(people["other_student"], booking.booking_id)
    with pytest.raises(PermissionDenied):
        api.delete_booking(people["student"], booking.booking_id)


def test_manager_is_read_only_for_bookings(api, people):
    resource, day, start, end = free_study_room_slot(api, people["student"])
    booking = _book(api, people["student"], resource, day, start, end)

    with pytest.raises(PermissionDenied):
        _book(api, people["manager"], resource, day, "08:00", "08:30")
    with pytest.raises(PermissionDenied):
        api.cancel_booking(people["manager"], booking.booking_id)
    assert api.get_booking(people["manager"], booking.booking_id) is not None


def test_two_sessions_racing_for_the_same_slot_only_one_wins(db_path, people):
    with Endpoints(db_path) as api:
        resource, day, start, end = free_study_room_slot(api, people["student"])
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def attempt(user):
        with Endpoints(db_path) as session:  # each tab has its own connection
            barrier.wait()
            try:
                _book(session, user, resource, day, start, end)
                outcomes.append("booked")
            except BookingError:
                outcomes.append("rejected")

    threads = [
        threading.Thread(target=attempt, args=(people[name],))
        for name in ("student", "other_student")
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert sorted(outcomes) == ["booked", "rejected"]


# -------------------------------------------------------------------- sign-in


def test_register_then_sign_in_with_password_and_email_code(api, outbox):
    student_id, email = "1999999", "smoke.student@example.invalid"

    pending = api.register_account(student_id, email, STRONG_PASSWORD, "Smoke Student")
    registered = api.verify_sign_in_code(pending.challenge_id, emailed_code(outbox[-1]))
    assert api.start_sign_in(student_id, "wrong-password-123") is None
    login = api.start_sign_in(student_id, STRONG_PASSWORD)
    signed_in = api.verify_sign_in_code(login.challenge_id, emailed_code(outbox[-1]))

    assert registered.role == signed_in.role == "Student"
    assert api.current_user(signed_in.user_id).user_id == signed_in.user_id


# ---------------------------------------------------------- analytics & privacy


def test_manager_report_covers_the_semester_and_exports_hold_no_personal_data(api, people):
    manager = people["manager"]

    report = api.analytics_report(manager, SEMESTER)
    tables = api.export_tables(report, manager)

    assert report.summary["total_bookings"] >= 3000
    assert set(tables) == set(api.export_columns())
    for name, table in tables.items():
        assert list(table.columns) == api.export_columns()[name], name
        leaked = table.astype(str).apply(lambda column: column.str.contains(PERSONAL_DATA))
        assert not leaked.to_numpy().any(), f"{name} export contains personal data"


def test_only_the_manager_can_open_analytics(api, people):
    for role in ("student", "staff"):
        with pytest.raises(PermissionDenied):
            api.analytics_report(people[role], SEMESTER)


def test_analytics_meet_the_two_second_target(tmp_path):
    result = Benchmark.run_benchmark(tmp_path / "benchmark.db")

    assert result["bookings"] == 3000
    assert result["retrieval_seconds"] + result["analysis_seconds"] < 2.0  # NFR-05


# ------------------------------------------------------------------ operations


def test_retention_job_runs_from_the_command_line(db_path):
    run = subprocess.run(
        [sys.executable, "-m", "features.retention.retention_service",
         "--db", str(db_path), "--today", "2026-12-04"],
        cwd=SRC, capture_output=True, text=True, timeout=120,
    )

    assert run.returncode == 0, run.stderr
    assert "Notices issued:" in run.stdout


def test_whole_app_boots_and_a_demo_user_reaches_the_dashboard(seeded_files, db_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "WARWICK_DATASET_PATH", seeded_files[1])
    app = AppTest.from_file(str(SRC / "frontend" / "app.py"), default_timeout=60)
    app.secrets["connections"] = {"app_db": {"url": f"sqlite:///{db_path}"}}
    app.run()

    assert not app.exception, app.exception
    assert not [b for b in app.button if b.label == "Purge Database"]  # ENV is not "dev"
    # The app opens on the landing page; its "Sign in" button leads to the sign-in form.
    [to_sign_in] = [b for b in app.button if b.key == "lp_cta_sign_in"]
    to_sign_in.click().run()
    assert not app.exception, app.exception
    sign_in = [b for b in app.button if b.label == "Sign in to demo account STU000001"]
    assert sign_in, "demo sign-in button missing"
    sign_in[0].click().run()

    assert not app.exception, app.exception
    assert app.session_state["user_id"] is not None


def test_dev_app_initialises_an_empty_database_and_purges_it(seeded_files, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    db_path = tmp_path / "empty.db"
    monkeypatch.setattr(config, "WARWICK_DATASET_PATH", seeded_files[1])
    app = AppTest.from_file(str(SRC / "frontend" / "app.py"), default_timeout=120)
    app.secrets["ENV"] = "dev"
    app.secrets["connections"] = {"app_db": {"url": f"sqlite:///{db_path}"}}
    app.run()

    assert not app.exception, app.exception
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] > 0
        connection.execute("INSERT INTO department (department_name) VALUES ('Purge marker')")

    [purge] = [b for b in app.button if b.label == "Purge Database"]
    purge.click().run()
    assert not app.exception, app.exception
    [delete] = [b for b in app.button if b.label == "Delete all data"]
    assert delete.disabled
    [confirm] = [t for t in app.text_input if t.label == "Type PURGE to confirm"]
    confirm.input("PURGE").run()
    [delete] = [b for b in app.button if b.label == "Delete all data"]
    delete.click().run()

    assert not app.exception, app.exception
    with sqlite3.connect(db_path) as connection:
        # Purged, then re-seeded by init_db on the rerun: the extra row is gone.
        assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] > 0
        assert connection.execute(
            "SELECT COUNT(*) FROM department WHERE department_name = 'Purge marker'"
        ).fetchone()[0] == 0
