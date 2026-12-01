import pytest

from models.errors import RepositoryIntegrityError
from repositories.auth_repository import AuthRepository
from repositories.database import Database


def _challenge(repo: AuthRepository, challenge_id: str = "c" * 20, token_hash: str = "t1"):
    repo.insert_challenge(
        challenge_id=challenge_id,
        user_id=1,
        purpose="login",
        code_hash="h",
        token_hash=token_hash,
        created_at="2026-12-01 09:00:00",
        expires_at="2026-12-01 09:10:00",
    )


def test_challenge_round_trip_and_single_consume(app_db):
    repo = AuthRepository(app_db)
    _challenge(repo)

    assert repo.fetch_challenge_by_token_hash("t1")["challenge_id"] == "c" * 20
    assert repo.latest_challenge_created_at(1, "login") == "2026-12-01 09:00:00"
    repo.record_challenge_failure("c" * 20)
    assert repo.fetch_challenge("c" * 20)["failed_attempts"] == 1
    assert repo.consume_challenge("c" * 20, "2026-12-01 09:01:00") is True
    assert repo.consume_challenge("c" * 20, "2026-12-01 09:02:00") is False


def test_open_challenges_are_retired(app_db):
    repo = AuthRepository(app_db)
    _challenge(repo, "a" * 20, "t1")
    _challenge(repo, "b" * 20, "t2")

    repo.consume_open_challenges(1, "login", "2026-12-01 09:05:00")

    assert all(repo.fetch_challenge(c * 20)["consumed_at"] for c in "ab")


def test_identity_is_unique_per_provider_subject(app_db):
    repo = AuthRepository(app_db)
    repo.insert_identity("google", "sub-1", 1, "s1@example.edu")

    assert repo.fetch_identity_user_id("google", "sub-1") == 1
    assert repo.fetch_identity_user_id("microsoft", "sub-1") is None
    with pytest.raises(RepositoryIntegrityError):
        with Database.write_transaction(app_db):
            repo.insert_identity("google", "sub-1", 2, "s2@example.edu")


def test_events_accept_only_known_actions(app_db):
    repo = AuthRepository(app_db)
    repo.insert_event("LOGIN_SUCCEEDED", user_id=1, institutional_id="STU000001", summary="ok")

    with pytest.raises(RepositoryIntegrityError):
        with Database.write_transaction(app_db):
            repo.insert_event("SOMETHING_ELSE", user_id=None, institutional_id=None, summary="x")
