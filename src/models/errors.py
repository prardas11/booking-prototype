"""Exceptions shared across layers."""


class RepositoryIntegrityError(Exception):
    """A SQLite integrity failure raised by a repository write."""


class BookingMoveConflict(Exception):
    """Both safe update orders conflict while moving a booking."""


class PermissionDenied(Exception):
    """The user's role does not allow the requested action."""


class ValidationError(Exception):
    def __init__(self, messages: list[str]):
        super().__init__("; ".join(messages))
        self.messages = messages


class BookingError(Exception):
    """A booking request that breaks a business rule (conflict, closed resource, ...)."""


class RegistrationError(ValueError):
    """A registration input that fails an eligibility or password check."""


class SignInError(ValueError):
    """A sign-in that cannot continue, with a message safe to show."""


class EmailDeliveryError(SignInError):
    """The sign-in email could not be sent (SMTP settings, network or provider refusal)."""


class DirectoryRejected(SignInError):
    """The mock directory says the person is unknown, inactive or has another role."""


class OidcSignInError(SignInError):
    """A Google/Microsoft identity that cannot be signed in."""


class ChallengeError(ValueError):
    """An email code or link that cannot be accepted."""


class ResendTooSoon(ChallengeError):
    """A new code was requested before the cooldown ended."""

    def __init__(self, seconds: int) -> None:
        super().__init__(f"Wait {seconds} seconds before requesting another code.")
        self.seconds = seconds
