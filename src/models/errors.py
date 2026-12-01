"""Exceptions shared across layers."""


class RepositoryIntegrityError(Exception):
    """A SQLite integrity failure raised by a repository write."""


class BookingMoveConflict(Exception):
    """Both safe update orders conflict while moving a booking."""
