"""Records shared by the sign-in features and the frontend."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

ChallengePurpose = Literal["login", "verify_email"]


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    body: str


@dataclass(frozen=True)
class IssuedChallenge:
    """A freshly issued email challenge. ``code`` and ``token`` exist only in memory."""

    challenge_id: str
    user_id: int
    purpose: ChallengePurpose
    code: str
    token: str
    expires_at: datetime


@dataclass(frozen=True)
class PendingSignIn:
    """Step 1 passed; the emailed code or link is still needed. Not a session."""

    challenge_id: str
    purpose: ChallengePurpose
    email_hint: str
    expires_at: datetime


@dataclass(frozen=True)
class DirectoryStatus:
    """What the mock directory check said about the signed-in person."""

    institutional_id: str
    role: str
    active: bool
    source: str  # "directory" or "mock-enrolled"
