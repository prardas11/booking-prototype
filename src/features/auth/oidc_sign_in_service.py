"""Map a Google / Microsoft identity (Streamlit ``st.user``) to an app account.

1. Provider from ``iss``; email required; Google must say the email is verified.
2. Mock directory check by email:
   - unknown → enrol with the mock role rule (Manager / Staff / Student), if enabled;
   - inactive → reject;
   - role on an existing account differs from the directory → reject.
3. Reuse the ``(provider, sub)`` link, or link the directory person's account,
   creating it (no password) when they have none.
Demo accounts are never matched: they have no directory record.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

import config
from features.auth.directory_check import NOT_ACTIVE_MESSAGE, NOT_FOUND_MESSAGE, DirectoryCheck
from models.errors import DirectoryRejected, OidcSignInError, RepositoryIntegrityError
from models.user import User
from repositories.auth_repository import AuthRepository
from repositories.database import Connection, Database
from repositories.user_repository import UserRepository


class OidcSignInService:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.users = UserRepository(connection)
        self.auth = AuthRepository(connection)
        self.directory = DirectoryCheck(connection)

    @staticmethod
    def provider_from_issuer(issuer: str | None) -> str | None:
        if not issuer:
            return None
        for provider, prefixes in config.OIDC_PROVIDERS.items():
            if any(issuer == prefix or issuer.startswith(prefix) for prefix in prefixes):
                return provider
        return None

    @staticmethod
    def _claim_email(claims: Mapping[str, Any]) -> str:
        return str(claims.get("email") or claims.get("preferred_username") or "").strip().lower()

    @staticmethod
    def _names(claims: Mapping[str, Any], email: str) -> tuple[str, str]:
        first = str(claims.get("given_name") or "").strip()
        last = str(claims.get("family_name") or "").strip()
        if not first:
            parts = str(claims.get("name") or "").split()
            if parts:
                first, last = parts[0], " ".join(parts[1:])
        if not first:
            first = email.partition("@")[0]
        return first, last or "-"

    def _event(self, action: str, user_id: int | None, ident: str | None, summary: str) -> None:
        if action == "REGISTER":
            self.users.insert_auth_audit(
                action,
                actor_user_id=user_id,
                student_id=None,
                institutional_id=ident,
                summary=summary,
            )
        else:
            self.auth.insert_event(action, user_id=user_id, institutional_id=ident, summary=summary)

    def sign_in_with_claims(
        self,
        claims: Mapping[str, Any],
        *,
        now: datetime | None = None,
        auto_enrol: bool | None = None,
    ) -> User:
        provider = self.provider_from_issuer(claims.get("iss"))
        subject = str(claims.get("sub") or "").strip()
        email = self._claim_email(claims)
        auto_enrol = config.AUTH_AUTO_ENROL if auto_enrol is None else auto_enrol
        stamp = (now or datetime.now()).isoformat(sep=" ", timespec="seconds")

        rejection: str | None = None
        if provider is None or not subject:
            rejection = "This sign-in provider is not supported."
        elif not DirectoryCheck.is_valid_email(email):
            rejection = "Your account did not share an email address."
        elif provider == "google" and claims.get("email_verified") is not True:
            rejection = "Verify your email with Google, then try again."
        if rejection is not None:
            with Database.write_transaction(self.connection):
                self._event("OIDC_REJECTED", None, None, f"OIDC sign-in rejected ({provider})")
            raise OidcSignInError(rejection)

        label = config.OIDC_PROVIDER_LABELS[provider]
        try:
            user_id, rejection = self._map_identity(
                provider, subject, email, claims, auto_enrol, stamp, label
            )
        except RepositoryIntegrityError as error:
            raise OidcSignInError(
                "This email is already used by another account. Contact support."
            ) from error
        if rejection is not None:
            raise OidcSignInError(rejection)
        user = self.users.fetch_session_user(user_id)
        if user is None:
            raise OidcSignInError("This account cannot sign in.")
        return user

    def _map_identity(
        self,
        provider: str,
        subject: str,
        email: str,
        claims: Mapping[str, Any],
        auto_enrol: bool,
        stamp: str,
        label: str,
    ) -> tuple[int | None, str | None]:
        user_id: int | None = None
        rejection: str | None = None
        with Database.write_transaction(self.connection):
            person = self.directory.find_by_email(email)
            linked_user_id = self.auth.fetch_identity_user_id(provider, subject)

            if person is None and linked_user_id is None and auto_enrol:
                first, last = self._names(claims, email)
                person = self.directory.enrol(email, first, last)
                self._event(
                    "DIRECTORY_ENROLLED",
                    None,
                    person.institutional_id,
                    f"Mock directory: new active {person.role} created at first sign-in",
                )

            if linked_user_id is not None:
                directory_id = self.users.fetch_user_directory_id(linked_user_id)
                if person is None or directory_id != person.institutional_id:
                    # The provider email no longer matches the linked directory record.
                    person = self.users.fetch_warwick_person(directory_id) if directory_id else None

            if person is None:
                rejection = NOT_FOUND_MESSAGE
            elif not person.active:
                rejection = NOT_ACTIVE_MESSAGE

            if rejection is None:
                if linked_user_id is not None:
                    user_id = linked_user_id
                else:
                    existing = self.users.fetch_registered_user_for_person(person.institutional_id)
                    if existing is not None:
                        user_id = existing.user_id
                    else:
                        user_id = self.users.insert_registered_person(
                            person, config.OIDC_ONLY_PASSWORD_MARKER
                        )
                        self._event(
                            "REGISTER",
                            user_id,
                            person.institutional_id,
                            f"{person.role} account created by {label} sign-in",
                        )
                    self.auth.insert_identity(provider, subject, user_id, email)
                    self._event(
                        "OIDC_LINKED", user_id, person.institutional_id, f"{label} identity linked"
                    )
                account = self.users.fetch_user(user_id)
                try:
                    self.directory.verify_account(account)
                except DirectoryRejected as error:
                    rejection = str(error)
                    user_id = None

            if rejection is None:
                self.users.set_email_verified(user_id, stamp)
                self._event(
                    "LOGIN_SUCCEEDED",
                    user_id,
                    person.institutional_id,
                    f"{person.role} signed in with {label}",
                )
            else:
                self._event(
                    "OIDC_REJECTED",
                    None,
                    person.institutional_id if person else None,
                    f"{label} sign-in rejected by directory check: {rejection}",
                )
        return user_id, rejection
