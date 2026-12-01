"""Google / Microsoft identity → mock directory check (incl. Staff/Manager) → account."""

import pytest

import config
from conftest import STRONG_PASSWORD
from features.auth.auth_service import AuthService
from features.auth.oidc_sign_in_service import OidcSignInService
from features.auth.registration_service import RegistrationService
from models.errors import OidcSignInError
from repositories.user_repository import UserRepository

GOOGLE = "https://accounts.google.com"
MICROSOFT = "https://login.microsoftonline.com/9188040d-6c67-4c5b-b112-36a304b66dad/v2.0"


def google(email: str, sub: str = "google-sub-1", **extra) -> dict:
    return {
        "is_logged_in": True,
        "iss": GOOGLE,
        "sub": sub,
        "email": email,
        "email_verified": True,
        "name": "Alex Sample",
        **extra,
    }


def _count(app_db, table: str) -> int:
    return app_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def _events(app_db, action: str) -> int:
    return app_db.execute(
        "SELECT COUNT(*) FROM auth_events WHERE action = ?", (action,)
    ).fetchone()[0]


@pytest.mark.parametrize(
    "issuer, provider",
    [
        (GOOGLE, "google"),
        ("accounts.google.com", "google"),
        (MICROSOFT, "microsoft"),
        ("https://evil.example.com", None),
        (None, None),
    ],
)
def test_provider_comes_from_issuer(issuer, provider):
    assert OidcSignInService.provider_from_issuer(issuer) == provider


@pytest.mark.parametrize(
    "email, role, institutional_id",
    [
        ("manager.new@example.org", "Manager", "3000001"),
        ("staff.new@example.org", "Staff", "2000001"),
        ("new.person@gmail.com", "Student", "1000001"),
    ],
)
def test_new_person_is_enrolled_with_the_mock_role(app_db, email, role, institutional_id):
    user = OidcSignInService(app_db).sign_in_with_claims(google(email), auto_enrol=True)

    assert (user.role, user.institutional_id) == (role, institutional_id)
    person = UserRepository(app_db).fetch_warwick_person(institutional_id)
    assert person.active and person.role == role
    password_hash = app_db.execute(
        "SELECT password_hash FROM users WHERE user_id = ?", (user.user_id,)
    ).fetchone()[0]
    assert password_hash == config.OIDC_ONLY_PASSWORD_MARKER
    assert _events(app_db, "DIRECTORY_ENROLLED") == 1


def test_listed_manager_email_gets_manager_role(app_db, monkeypatch):
    monkeypatch.setattr(config, "MOCK_MANAGER_EMAILS", frozenset({"pat@gmail.com"}))

    user = OidcSignInService(app_db).sign_in_with_claims(google("Pat@Gmail.com"), auto_enrol=True)

    assert user.role == "Manager"


def test_directory_staff_without_account_gets_one_with_directory_role(app_db, add_person):
    add_person(institutional_id="2345678", email="pat@example.org", role="Staff")

    user = OidcSignInService(app_db).sign_in_with_claims(google("Pat@Example.org"))

    assert (user.institutional_id, user.role) == ("2345678", "Staff")
    assert _count(app_db, "auth_identities") == 1
    assert UserRepository(app_db).fetch_email_verified_at(user.user_id) is not None


def test_directory_role_beats_the_email_rule(app_db, add_person):
    # Listed as Student even though the name starts with "manager".
    add_person(institutional_id="1555555", email="manager.fan@example.org", role="Student")

    user = OidcSignInService(app_db).sign_in_with_claims(google("manager.fan@example.org"))

    assert user.role == "Student"


def test_existing_password_account_is_linked_not_duplicated(app_db, add_person):
    registered = RegistrationService(app_db).register_account(
        "3234567", "lee@example.org", STRONG_PASSWORD
    )

    user = OidcSignInService(app_db).sign_in_with_claims(google("lee@example.org"))

    assert user == registered
    assert AuthService(app_db).authenticate("3234567", STRONG_PASSWORD) == user
    assert _count(app_db, "users") == 5


def test_second_sign_in_reuses_the_link(app_db, add_person):
    add_person()
    service = OidcSignInService(app_db)
    first = service.sign_in_with_claims(google("alex.sample@example.com"))
    second = service.sign_in_with_claims(google("alex.sample@example.com"))

    assert first == second and _count(app_db, "auth_identities") == 1


def test_inactive_manager_is_rejected(app_db, add_person):
    add_person(institutional_id="3000009", email="m@example.org", role="Manager", active=False)

    with pytest.raises(OidcSignInError, match="not an active"):
        OidcSignInService(app_db).sign_in_with_claims(google("m@example.org"))
    assert _count(app_db, "auth_identities") == 0


def test_linked_staff_made_inactive_is_rejected(app_db, add_person):
    add_person(institutional_id="2000009", email="s@example.org", role="Staff")
    service = OidcSignInService(app_db)
    service.sign_in_with_claims(google("s@example.org"))
    add_person(institutional_id="2000009", email="s@example.org", role="Staff", active=False)

    with pytest.raises(OidcSignInError, match="not an active"):
        service.sign_in_with_claims(google("s@example.org"))


def test_role_changed_in_directory_is_rejected(app_db, add_person):
    add_person(institutional_id="2000009", email="s@example.org", role="Staff")
    service = OidcSignInService(app_db)
    service.sign_in_with_claims(google("s@example.org"))
    add_person(institutional_id="2000009", email="s@example.org", role="Manager")

    with pytest.raises(OidcSignInError, match="lists you as Manager"):
        service.sign_in_with_claims(google("s@example.org"))


def test_unknown_email_is_rejected_when_auto_enrol_is_off(app_db):
    with pytest.raises(OidcSignInError, match="not in the university directory"):
        OidcSignInService(app_db).sign_in_with_claims(
            google("manager.x@gmail.com"), auto_enrol=False
        )
    assert _count(app_db, "warwick_people") == 0


def test_unverified_google_email_is_rejected(app_db, add_person):
    add_person()

    with pytest.raises(OidcSignInError, match="Verify your email"):
        OidcSignInService(app_db).sign_in_with_claims(
            google("alex.sample@example.com", email_verified=False)
        )


def test_microsoft_identity_uses_preferred_username(app_db, add_person):
    add_person(institutional_id="2222222", email="staff@contoso.example", role="Staff")

    user = OidcSignInService(app_db).sign_in_with_claims(
        {"iss": MICROSOFT, "sub": "ms-1", "preferred_username": "staff@contoso.example"}
    )

    assert user.role == "Staff"


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://evil.example.com", "sub": "x", "email": "a@b.com", "email_verified": True},
        {"iss": GOOGLE, "sub": "", "email": "a@b.com", "email_verified": True},
        {"iss": GOOGLE, "sub": "x", "email_verified": True},
    ],
)
def test_bad_claims_are_rejected_and_recorded(app_db, claims):
    with pytest.raises(OidcSignInError):
        OidcSignInService(app_db).sign_in_with_claims(claims, auto_enrol=True)
    assert _events(app_db, "OIDC_REJECTED") == 1


def test_demo_account_email_never_maps_to_the_demo_account(app_db, users):
    service = OidcSignInService(app_db)
    # s1@example.edu belongs to the seeded demo student STU000001 (no directory record).
    with pytest.raises(OidcSignInError):
        service.sign_in_with_claims(google("s1@example.edu"), auto_enrol=False)
    with pytest.raises(OidcSignInError, match="already used"):
        service.sign_in_with_claims(google("s1@example.edu"), auto_enrol=True)
    assert _count(app_db, "auth_identities") == 0
