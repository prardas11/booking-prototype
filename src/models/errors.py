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
