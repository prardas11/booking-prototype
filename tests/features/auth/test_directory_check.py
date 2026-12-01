"""Mock directory: active Student / Staff / Manager check and the role rule for new emails."""

import pytest

import config
from features.auth.directory_check import DirectoryCheck
from models.errors import DirectoryRejected
from models.user import User


@pytest.mark.parametrize(
    "email, role",
    [
        ("manager.jo@example.org", "Manager"),
        ("mgr-ops@example.org", "Manager"),
        ("staff.sam@example.org", "Staff"),
        ("STAFF@uni.example", "Staff"),
        ("alex@gmail.com", "Student"),
        ("my.manager@example.org", "Student"),  # only the start of the name counts
    ],
)
def test_mock_role_from_email_name(email, role):
    assert DirectoryCheck.mock_role_for_email(email) == role


def test_listed_emails_win_over_the_name_rule(monkeypatch):
    monkeypatch.setattr(config, "MOCK_MANAGER_EMAILS", frozenset({"alex@gmail.com"}))
    monkeypatch.setattr(config, "MOCK_STAFF_EMAILS", frozenset({"manager.x@example.org"}))

    assert DirectoryCheck.mock_role_for_email("Alex@Gmail.com") == "Manager"
    assert DirectoryCheck.mock_role_for_email("manager.x@example.org") == "Staff"


def _user(institutional_id: str, role: str) -> User:
    return User(1, institutional_id, "Someone", role, "Engineering")


def test_active_staff_and_manager_pass(app_db, add_person):
    add_person(institutional_id="2000001", email="s@example.org", role="Staff")
    add_person(institutional_id="3000001", email="m@example.org", role="Manager")

    check = DirectoryCheck(app_db)
    assert check.verify_account(_user("2000001", "Staff")).role == "Staff"
    assert check.verify_account(_user("3000001", "Manager")).role == "Manager"


def test_inactive_and_unknown_people_fail(app_db, add_person):
    add_person(institutional_id="2000001", email="s@example.org", role="Staff", active=False)

    check = DirectoryCheck(app_db)
    with pytest.raises(DirectoryRejected, match="not an active"):
        check.verify_account(_user("2000001", "Staff"))
    with pytest.raises(DirectoryRejected, match="not in the university directory"):
        check.verify_account(_user("2999999", "Staff"))


def test_role_mismatch_fails(app_db, add_person):
    add_person(institutional_id="2000001", email="s@example.org", role="Manager")

    with pytest.raises(DirectoryRejected, match="lists you as Manager"):
        DirectoryCheck(app_db).verify_account(_user("2000001", "Staff"))


@pytest.mark.parametrize(
    "email, role, first_id, course",
    [
        ("new.student@gmail.com", "Student", "1000001", 1),
        ("staff.new@example.org", "Staff", "2000001", None),
        ("manager.new@example.org", "Manager", "3000001", None),
    ],
)
def test_enrol_uses_the_role_id_range(app_db, email, role, first_id, course):
    person = DirectoryCheck(app_db).enrol(email, "New", "Person")

    assert (person.role, person.institutional_id, person.course_id) == (role, first_id, course)
    assert person.active


def test_status_for_reports_the_directory_view(app_db, add_person):
    add_person(institutional_id="3000001", email="m@example.org", role="Manager")

    status = DirectoryCheck(app_db).status_for(_user("3000001", "Manager"))

    assert (status.role, status.active) == ("Manager", True)
    assert DirectoryCheck(app_db).status_for(_user("STU000001", "Student")) is None
