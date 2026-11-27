"""Small Streamlit helpers shared by the pages. Presentation only."""

from datetime import date, timedelta

import streamlit as st

from booking_app import config
from booking_app.auth import PermissionDenied
from booking_app.models import DateRange
from booking_app.services import reference_service
from booking_app.services.booking_service import BookingError
from booking_app.validation import ValidationError

_FLASH_KEY = "_flash"


def is_dark() -> bool:
    try:
        return st.context.theme.type == "dark"
    except AttributeError:
        return False


def flash(message: str, kind: str = "success") -> None:
    """Show a message after the next rerun."""
    st.session_state[_FLASH_KEY] = (kind, message)


def show_flash() -> None:
    kind, message = st.session_state.pop(_FLASH_KEY, (None, None))
    if kind == "success":
        st.success(message, icon="✅")
    elif kind == "info":
        st.info(message, icon="ℹ️")


def show_error(error: Exception) -> None:
    if isinstance(error, ValidationError):
        st.error(
            "Please fix the following:\n\n" + "\n".join(f"- {m}" for m in error.messages),
            icon="⚠️",
        )
    elif isinstance(error, PermissionDenied):
        st.error(f"Not allowed: {error}", icon="🚫")
    elif isinstance(error, BookingError):
        st.error(str(error), icon="⚠️")
    else:
        raise error


def period_picker(connection, key: str) -> DateRange | None:
    """Choose an analytics period. Seeded data is a past semester, so offer it as a preset."""
    today = date.today()
    bounds = reference_service.booking_date_bounds(connection)
    days = config.DEFAULT_ANALYTICS_DAYS
    options = {f"Last {days} days": DateRange(today - timedelta(days=days - 1), today)}
    if bounds:
        first, last = bounds
        options[f"Last {days} days with bookings (to {last:%d %b %Y})"] = DateRange(
            max(first, last - timedelta(days=days - 1)), last
        )
        options[f"All bookings ({first:%d %b %Y} – {last:%d %b %Y})"] = DateRange(first, last)
    options["Custom range"] = None

    labels = list(options)
    default = 1 if bounds and bounds[1] < today - timedelta(days=days) else 0
    choice = st.selectbox("Period", labels, index=default, key=f"{key}_preset")
    if options[choice] is not None:
        return options[choice]

    start_default, end_default = bounds if bounds else (today - timedelta(days=days - 1), today)
    picked = st.date_input(
        "Custom range (start and end dates)",
        value=(start_default, end_default),
        key=f"{key}_custom",
        format="DD/MM/YYYY",
    )
    if not isinstance(picked, tuple) or len(picked) != 2:
        st.info("Choose both a start and an end date.")
        return None
    return DateRange(picked[0], picked[1])


def percent(value: float) -> str:
    return f"{value:.1%}"
