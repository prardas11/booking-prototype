"""One-time email codes and links: the second sign-in step and email verification.

Only HMAC-SHA256 digests are stored. A code is bound to its challenge ID, so a code
from one challenge never works for another. Each challenge is single use, expires,
and dies after ``EMAIL_CODE_MAX_ATTEMPTS`` wrong codes.
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

import config
from models.errors import ChallengeError, ResendTooSoon
from models.sign_in import IssuedChallenge
from repositories.auth_repository import AuthRepository
from repositories.database import Connection, Database

PURPOSES = ("login", "verify_email")
INVALID_MESSAGE = "That code is not valid or has expired. Request a new code."
TOO_MANY_MESSAGE = "Too many incorrect codes. Start again to get a new code."
_PROCESS_PEPPER = secrets.token_bytes(32)


class EmailCodeService:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.auth = AuthRepository(connection)

    # ----------------------------------------------------------- hashing

    @staticmethod
    def _pepper() -> bytes:
        return config.AUTH_OTP_PEPPER.encode("utf-8") or _PROCESS_PEPPER

    @classmethod
    def _digest(cls, kind: str, value: str) -> str:
        return hmac.new(cls._pepper(), f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()

    @classmethod
    def code_hash(cls, challenge_id: str, code: str) -> str:
        return cls._digest("code", f"{challenge_id}:{code}")

    @classmethod
    def token_hash(cls, token: str) -> str:
        return cls._digest("token", token)

    @staticmethod
    def _stamp(moment: datetime) -> str:
        return moment.isoformat(sep=" ", timespec="seconds")

    @staticmethod
    def sign_in_link(token: str) -> str:
        return f"{config.APP_BASE_URL}/?auth_token={token}"

    # ------------------------------------------------------------ issue

    def issue(self, user_id: int, purpose: str, *, now: datetime | None = None) -> IssuedChallenge:
        """Create a challenge, retiring this user's older open ones for the same purpose."""
        if purpose not in PURPOSES:
            raise ValueError(f"Unknown challenge purpose: {purpose}")
        now = now or datetime.now()
        challenge_id = secrets.token_urlsafe(18)
        code = "".join(str(secrets.randbelow(10)) for _ in range(config.EMAIL_CODE_LENGTH))
        token = secrets.token_urlsafe(32)
        expires_at = now + timedelta(minutes=config.EMAIL_CODE_TTL_MINUTES)
        with Database.write_transaction(self.connection):
            latest = self.auth.latest_challenge_created_at(user_id, purpose)
            if latest is not None:
                elapsed = (now - datetime.fromisoformat(latest)).total_seconds()
                if elapsed < config.EMAIL_CODE_RESEND_SECONDS:
                    raise ResendTooSoon(int(config.EMAIL_CODE_RESEND_SECONDS - elapsed) + 1)
            self.auth.consume_open_challenges(user_id, purpose, self._stamp(now))
            self.auth.insert_challenge(
                challenge_id=challenge_id,
                user_id=user_id,
                purpose=purpose,
                code_hash=self.code_hash(challenge_id, code),
                token_hash=self.token_hash(token),
                created_at=self._stamp(now),
                expires_at=self._stamp(expires_at),
            )
        return IssuedChallenge(challenge_id, user_id, purpose, code, token, expires_at)

    def details(self, challenge_id: str) -> dict | None:
        return self.auth.fetch_challenge(challenge_id)

    # ----------------------------------------------------------- verify

    @staticmethod
    def _problem(challenge: dict | None, now: datetime) -> str | None:
        if challenge is None or challenge["consumed_at"] is not None:
            return INVALID_MESSAGE
        if datetime.fromisoformat(challenge["expires_at"]) <= now:
            return INVALID_MESSAGE
        if challenge["failed_attempts"] >= config.EMAIL_CODE_MAX_ATTEMPTS:
            return TOO_MANY_MESSAGE
        return None

    def verify_code(self, challenge_id: str, code: str, *, now: datetime | None = None) -> dict:
        """Consume the challenge when ``code`` matches; return the challenge row."""
        now = now or datetime.now()
        code = "".join(code.split())
        # Raise after the transaction so a wrong-code count is committed, not rolled back.
        with Database.write_transaction(self.connection):
            challenge = self.auth.fetch_challenge(challenge_id)
            failure = self._problem(challenge, now)
            if failure is None:
                if not hmac.compare_digest(
                    challenge["code_hash"], self.code_hash(challenge_id, code)
                ):
                    self.auth.record_challenge_failure(challenge_id)
                    attempts = challenge["failed_attempts"] + 1
                    failure = (
                        TOO_MANY_MESSAGE
                        if attempts >= config.EMAIL_CODE_MAX_ATTEMPTS
                        else INVALID_MESSAGE
                    )
                elif not self.auth.consume_challenge(challenge_id, self._stamp(now)):
                    failure = INVALID_MESSAGE
        if failure is not None:
            raise ChallengeError(failure)
        return challenge

    def verify_token(self, token: str, *, now: datetime | None = None) -> dict:
        """Consume the challenge that owns this link token; return the challenge row."""
        now = now or datetime.now()
        with Database.write_transaction(self.connection):
            challenge = self.auth.fetch_challenge_by_token_hash(self.token_hash(token.strip()))
            failure = self._problem(challenge, now)
            if failure is None and not self.auth.consume_challenge(
                challenge["challenge_id"], self._stamp(now)
            ):
                failure = INVALID_MESSAGE
        if failure is not None:
            raise ChallengeError(failure)
        return challenge
