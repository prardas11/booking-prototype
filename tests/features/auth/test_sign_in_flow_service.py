"""Password + emailed code/link (2FA), the directory role check, and no demo logins."""

from datetime import datetime, timedelta

import pytest

import config
from conftest import STRONG_PASSWORD, emailed_code, emailed_token
from features.auth.auth_service import AuthService
from features.auth.registration_service import RegistrationService
from features.auth.sign_in_flow_service import SignInFlowService
from models.errors import ChallengeError, DirectoryRejected, ResendTooSoon, SignInError
from models.sign_in import PendingSignIn
from repositories.user_repository import UserRepository

NOW = datetime(2026, 12, 1, 9, 0, 0)


def _register(app_db, add_person, institutional_id="1234567", email="alex.sample@example.com",
              role="Student"):
    """Register a new person; registration adds them to the registry (role from the ID)."""
    user = RegistrationService(app_db).register_account(institutional_id, email, STRONG_PASSWORD)
    assert user.role == role
    return user


def _events(app_db) -> list[str]:
    return [r[0] for r in app_db.execute("SELECT action FROM auth_events ORDER BY event_id")]


def test_correct_password_alone_does_not_create_a_session(app_db, add_person, outbox):
    user = _register(app_db, add_person)

    pending = SignInFlowService(app_db).start_password_sign_in(
        "1234567", STRONG_PASSWORD, now=NOW
    )

    assert isinstance(pending, PendingSignIn) and pending.purpose == "login"
    assert pending.email_hint == "al•••••••••@example.com"
    assert [m.to for m in outbox] == ["alex.sample@example.com"]
    assert UserRepository(app_db).fetch_email_verified_at(user.user_id) is None


@pytest.mark.parametrize(
    "institutional_id, email, role",
    [
        ("1234567", "alex.sample@example.com", "Student"),
        ("2234567", "pat.staff@example.org", "Staff"),
        ("3234567", "lee.manager@example.org", "Manager"),
    ],
)
def test_each_role_signs_in_with_password_then_code(app_db, add_person, outbox,
                                                    institutional_id, email, role):
    registered = _register(app_db, add_person, institutional_id, email, role)
    flow = SignInFlowService(app_db)

    pending = flow.start_password_sign_in(institutional_id, STRONG_PASSWORD, now=NOW)
    user = flow.complete_with_code(pending.challenge_id, emailed_code(outbox[-1]), now=NOW)

    assert user == registered and user.role == role
    assert UserRepository(app_db).fetch_email_verified_at(user.user_id) == "2026-12-01 09:00:00"
    assert _events(app_db)[-2:] == ["OTP_SENT", "LOGIN_SUCCEEDED"]


def test_password_then_link_signs_in(app_db, add_person, outbox):
    registered = _register(app_db, add_person)
    flow = SignInFlowService(app_db)
    flow.start_password_sign_in("1234567", STRONG_PASSWORD, now=NOW)

    assert flow.complete_with_link(emailed_token(outbox[-1]), now=NOW) == registered


def test_wrong_password_sends_no_email_and_keeps_lockout(app_db, add_person, outbox):
    _register(app_db, add_person)
    flow = SignInFlowService(app_db)

    for attempt in range(config.LOGIN_FAILURE_LIMIT):
        assert flow.start_password_sign_in(
            "1234567", "wrong-password", now=NOW + timedelta(seconds=attempt)
        ) is None
    assert flow.start_password_sign_in(
        "1234567", STRONG_PASSWORD, now=NOW + timedelta(minutes=1)
    ) is None
    assert outbox == []


def test_wrong_code_is_recorded_and_never_signs_in(app_db, add_person, outbox):
    _register(app_db, add_person)
    flow = SignInFlowService(app_db)
    pending = flow.start_password_sign_in("1234567", STRONG_PASSWORD, now=NOW)
    code = emailed_code(outbox[-1])

    with pytest.raises(ChallengeError):
        flow.complete_with_code(pending.challenge_id, "000000" if code != "000000" else "1", now=NOW)
    assert "OTP_FAILED" in _events(app_db)


def test_inactive_staff_member_is_stopped_before_any_email(app_db, add_person, outbox):
    _register(app_db, add_person, "2234567", "pat.staff@example.org", "Staff")
    add_person(institutional_id="2234567", email="pat.staff@example.org", role="Staff",
               active=False)

    with pytest.raises(DirectoryRejected, match="not an active"):
        SignInFlowService(app_db).start_password_sign_in("2234567", STRONG_PASSWORD, now=NOW)
    assert outbox == []
    assert _events(app_db) == ["DIRECTORY_ENROLLED", "DIRECTORY_REJECTED"]


def test_role_changed_in_directory_blocks_sign_in_and_session(app_db, add_person, outbox):
    staff = _register(app_db, add_person, "2234567", "pat.staff@example.org", "Staff")
    flow = SignInFlowService(app_db)
    assert flow.session_user(staff.user_id) == staff

    add_person(institutional_id="2234567", email="pat.staff@example.org", role="Manager")

    with pytest.raises(DirectoryRejected, match="lists you as Manager"):
        flow.start_password_sign_in("2234567", STRONG_PASSWORD, now=NOW)
    assert flow.session_user(staff.user_id) is None


def test_session_ends_when_directory_marks_person_inactive(app_db, add_person):
    user = _register(app_db, add_person)
    flow = SignInFlowService(app_db)
    assert flow.session_user(user.user_id) == user

    add_person(active=False)

    assert flow.session_user(user.user_id) is None


def test_registration_verification_code_signs_in(app_db, add_person, outbox):
    user = _register(app_db, add_person, "3234567", "lee.manager@example.org", "Manager")
    flow = SignInFlowService(app_db)

    pending = flow.start_email_verification(user, now=NOW)
    signed_in = flow.complete_with_code(pending.challenge_id, emailed_code(outbox[-1]), now=NOW)

    assert pending.purpose == "verify_email" and signed_in.role == "Manager"


def test_resend_respects_cooldown(app_db, add_person, outbox):
    _register(app_db, add_person)
    flow = SignInFlowService(app_db)
    pending = flow.start_password_sign_in("1234567", STRONG_PASSWORD, now=NOW)

    with pytest.raises(ResendTooSoon):
        flow.resend_code(pending.challenge_id, now=NOW)
    renewed = flow.resend_code(pending.challenge_id, now=NOW + timedelta(minutes=2))

    assert renewed.challenge_id != pending.challenge_id and len(outbox) == 2


@pytest.mark.parametrize("code", ["STU000001", "STF000001", "MGR000001"])
def test_demo_accounts_have_no_password_but_can_use_mock_login(app_db, users, code, outbox):
    flow = SignInFlowService(app_db)
    assert flow.start_password_sign_in(code, "", now=NOW) is None
    assert flow.start_password_sign_in(code, STRONG_PASSWORD, now=NOW) is None
    assert outbox == []

    user = flow.mock_sign_in(code.lower())
    assert user.institutional_id == code
    assert flow.session_user(user.user_id) == user


def test_demo_panel_lists_the_seeded_accounts(app_db, users):
    assert {u.institutional_id for u in SignInFlowService(app_db).demo_accounts()} == {
        u.institutional_id for u in users.values()
    }


def test_mock_login_off_hides_demo_accounts_and_sessions(app_db, users, monkeypatch):
    monkeypatch.setattr(config, "MOCK_LOGIN_ENABLED", False)
    flow = SignInFlowService(app_db)

    assert flow.demo_accounts() == []
    assert all(flow.session_user(u.user_id) is None for u in users.values())
    with pytest.raises(SignInError, match="turned off"):
        flow.mock_sign_in("STU000001")


@pytest.mark.parametrize("role", ["Student", "Staff", "Manager"])
def test_mock_login_by_registry_id_maps_to_the_person(app_db, add_person, role):
    institutional_id = {"Student": "1000005", "Staff": "2000005", "Manager": "3000005"}[role]
    add_person(institutional_id=institutional_id, email=f"{role.lower()}@example.org", role=role)
    flow = SignInFlowService(app_db)

    first = flow.mock_sign_in(institutional_id)
    second = flow.mock_sign_in(institutional_id)

    assert first == second and first.role == role
    assert flow.session_user(first.user_id) == first
    hash_ = app_db.execute(
        "SELECT password_hash FROM users WHERE user_id = ?", (first.user_id,)
    ).fetchone()[0]
    assert hash_ == config.MOCK_LOGIN_PASSWORD_MARKER


def test_mock_login_rejects_unknown_and_inactive_ids(app_db, add_person):
    add_person(institutional_id="2000007", email="gone@example.org", role="Staff", active=False)
    flow = SignInFlowService(app_db)

    with pytest.raises(SignInError, match="not in the registry"):
        flow.mock_sign_in("1999999")
    with pytest.raises(DirectoryRejected, match="not an active"):
        flow.mock_sign_in("2000007")


def test_oidc_only_accounts_have_no_usable_password(app_db, add_person):
    person = add_person(institutional_id="1777777", email="o@example.com")
    UserRepository(app_db).insert_registered_person(person, config.OIDC_ONLY_PASSWORD_MARKER)
    app_db.commit()

    assert AuthService(app_db).authenticate("1777777", config.OIDC_ONLY_PASSWORD_MARKER) is None


class _BrokenNotifier:
    def send(self, message):
        from models.errors import EmailDeliveryError

        raise EmailDeliveryError("smtp-auth")


def test_failed_email_gives_a_clear_error_and_no_cooldown(app_db, outbox):
    from models.errors import EmailDeliveryError

    user = RegistrationService(app_db).register_account(
        "3234567", "lee.manager@example.org", STRONG_PASSWORD
    )
    broken = SignInFlowService(app_db, notifier=_BrokenNotifier())

    with pytest.raises(EmailDeliveryError, match="Your account was created"):
        broken.start_email_verification(user, now=NOW)
    with pytest.raises(EmailDeliveryError, match="couldn't send your sign-in code"):
        broken.start_password_sign_in("3234567", STRONG_PASSWORD, now=NOW)
    assert app_db.execute("SELECT COUNT(*) FROM auth_challenges").fetchone()[0] == 0

    # Once email works, a code can be sent straight away (no 60-second wait).
    pending = SignInFlowService(app_db).start_password_sign_in("3234567", STRONG_PASSWORD, now=NOW)
    assert pending is not None and len(outbox) == 1
