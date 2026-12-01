from datetime import datetime, timedelta

import pytest

import config
from features.auth.email_code_service import EmailCodeService
from models.errors import ChallengeError, ResendTooSoon
from repositories.auth_repository import AuthRepository
from repositories.user_repository import UserRepository

NOW = datetime(2026, 12, 1, 9, 0, 0)


def _user_id(app_db) -> int:
    return UserRepository(app_db).fetch_user_by_institutional_id("STU000001").user_id


def _wrong(code: str) -> str:
    return "000000" if code != "000000" else "111111"


def test_codes_and_tokens_are_only_stored_as_hashes(app_db):
    issued = EmailCodeService(app_db).issue(_user_id(app_db), "login", now=NOW)

    row = AuthRepository(app_db).fetch_challenge(issued.challenge_id)
    assert len(issued.code) == config.EMAIL_CODE_LENGTH and issued.code.isdigit()
    dump = "\n".join(app_db.iterdump())
    assert issued.token not in dump
    assert row["code_hash"] == EmailCodeService.code_hash(issued.challenge_id, issued.code)


def test_correct_code_is_accepted_once(app_db):
    service = EmailCodeService(app_db)
    issued = service.issue(_user_id(app_db), "login", now=NOW)

    assert service.verify_code(issued.challenge_id, f" {issued.code} ", now=NOW)["user_id"]
    with pytest.raises(ChallengeError):
        service.verify_code(issued.challenge_id, issued.code, now=NOW)


def test_code_hash_is_bound_to_its_challenge(app_db):
    service = EmailCodeService(app_db)
    first = service.issue(_user_id(app_db), "login", now=NOW)
    second = service.issue(2, "login", now=NOW)

    stored = AuthRepository(app_db).fetch_challenge(second.challenge_id)["code_hash"]
    assert EmailCodeService.code_hash(first.challenge_id, second.code) != stored


def test_expired_code_is_rejected(app_db):
    service = EmailCodeService(app_db)
    issued = service.issue(_user_id(app_db), "login", now=NOW)
    later = NOW + timedelta(minutes=config.EMAIL_CODE_TTL_MINUTES, seconds=1)

    with pytest.raises(ChallengeError, match="expired"):
        service.verify_code(issued.challenge_id, issued.code, now=later)


def test_wrong_codes_are_counted_and_lock_the_challenge(app_db):
    service = EmailCodeService(app_db)
    issued = service.issue(_user_id(app_db), "login", now=NOW)

    for _ in range(config.EMAIL_CODE_MAX_ATTEMPTS - 1):
        with pytest.raises(ChallengeError, match="not valid"):
            service.verify_code(issued.challenge_id, _wrong(issued.code), now=NOW)
    with pytest.raises(ChallengeError, match="Too many"):
        service.verify_code(issued.challenge_id, _wrong(issued.code), now=NOW)

    row = AuthRepository(app_db).fetch_challenge(issued.challenge_id)
    assert row["failed_attempts"] == config.EMAIL_CODE_MAX_ATTEMPTS
    with pytest.raises(ChallengeError, match="Too many"):
        service.verify_code(issued.challenge_id, issued.code, now=NOW)


def test_resend_has_a_cooldown_and_retires_the_old_challenge(app_db):
    service = EmailCodeService(app_db)
    user_id = _user_id(app_db)
    first = service.issue(user_id, "login", now=NOW)

    with pytest.raises(ResendTooSoon):
        service.issue(user_id, "login", now=NOW + timedelta(seconds=10))

    later = NOW + timedelta(seconds=config.EMAIL_CODE_RESEND_SECONDS)
    second = service.issue(user_id, "login", now=later)
    with pytest.raises(ChallengeError):
        service.verify_code(first.challenge_id, first.code, now=later)
    service.verify_code(second.challenge_id, second.code, now=later)


def test_link_token_is_single_use(app_db):
    service = EmailCodeService(app_db)
    issued = service.issue(_user_id(app_db), "verify_email", now=NOW)

    assert service.verify_token(issued.token, now=NOW)["purpose"] == "verify_email"
    with pytest.raises(ChallengeError):
        service.verify_token(issued.token, now=NOW)
    with pytest.raises(ChallengeError):
        service.verify_token("made-up-token", now=NOW)


def test_sign_in_link_uses_the_configured_base_url(monkeypatch):
    monkeypatch.setattr(config, "APP_BASE_URL", "https://booking.test")

    assert EmailCodeService.sign_in_link("abc") == "https://booking.test/?auth_token=abc"
