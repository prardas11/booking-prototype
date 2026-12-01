"""Small Streamlit helpers shared by the pages. Presentation only."""

import re
from datetime import date, datetime, timedelta
from html import escape

import streamlit as st

from booking_app import config
from booking_app.auth import PermissionDenied
from booking_app.models import Booking, DateRange
from booking_app.services import reference_service
from booking_app.services.booking_service import BookingError
from booking_app.validation import ValidationError

_FLASH_KEY = "_flash"
_TIME_FORMAT_KEY = "time_display_format"
_SCHEDULED_SORT = "Booking schedule date"
_CREATED_SORT = "Created on"


def format_date(value: str | date | datetime) -> str:
    if isinstance(value, str):
        value = date.fromisoformat(value[:10])
    return value.strftime("%d/%b/%Y")


def format_time(value: str, display: str | None = None) -> str:
    display = display or st.session_state.get(_TIME_FORMAT_KEY, "24-hour")
    if display == "24-hour":
        return value
    parsed = datetime.strptime(value, "%H:%M")
    hour = parsed.strftime("%I").lstrip("0") or "12"
    return f"{hour}:{parsed:%M} {parsed:%p}"


def booking_category(booking: Booking, today: date | None = None) -> str:
    today = today or date.today()
    if booking.status == "Cancelled":
        return "cancelled"
    if booking.status in ("Attended", "No-show") or date.fromisoformat(
        booking.booking_date
    ) < today:
        return "past"
    if booking.status == "Booked" and date.fromisoformat(booking.booking_date) >= today:
        return "active"
    return "past"


def categorize_bookings(
    bookings: list[Booking], today: date | None = None
) -> dict[str, list[Booking]]:
    grouped = {"active": [], "cancelled": [], "past": []}
    for booking in bookings:
        grouped[booking_category(booking, today)].append(booking)
    return grouped


def sort_bookings(
    bookings: list[Booking], sort_by: str = _SCHEDULED_SORT
) -> list[Booking]:
    if sort_by == _CREATED_SORT:
        return sorted(
            bookings,
            key=lambda booking: (
                booking.created_at,
                booking.booking_date,
                booking.start_time,
                booking.booking_id,
            ),
            reverse=True,
        )
    return sorted(
        bookings,
        key=lambda booking: (
            booking.booking_date,
            booking.start_time,
            booking.booking_id,
        ),
    )


def sort_picker(key: str) -> str:
    return st.selectbox(
        "Sort by",
        [_SCHEDULED_SORT, _CREATED_SORT],
        key=f"{key}_sort",
    )


def navigate_to_booking(
    booking_id: int,
    *,
    mode: str = "view",
    tab: str = "Active bookings",
    confirm_cancel: bool = False,
) -> None:
    st.session_state["selected_booking_id"] = booking_id
    st.session_state["selected_booking_mode"] = mode
    st.session_state["manage_default_tab"] = tab
    if confirm_cancel:
        st.session_state["pending_cancel_booking_id"] = booking_id
    st.switch_page(st.session_state["_pages"]["manage"])


def clear_booking_navigation_state() -> None:
    for key in (
        "create_success",
        "selected_booking_id",
        "selected_booking_mode",
        "manage_default_tab",
        "pending_cancel_booking_id",
        "pending_delete_booking_id",
        "manage_booking_tabs",
        "search_booking_tabs",
        "manage_booking_lookup",
    ):
        st.session_state.pop(key, None)


def booking_table_header(labels: list[str], widths: list[int]) -> None:
    columns = st.columns(widths)
    for column, label in zip(columns, labels):
        column.markdown(
            f"<span style='color: #552D62; font-weight: 700;'>"
            f"{escape(label)}</span>",
            unsafe_allow_html=True,
        )


def render_time_preference() -> None:
    st.session_state.setdefault(_TIME_FORMAT_KEY, "24-hour")
    st.selectbox(
        "🕒 Time format",
        ["24-hour", "12-hour"],
        key=_TIME_FORMAT_KEY,
    )


def page_header(title: str, description: str, *, icon: str) -> None:
    st.title(f"{icon} {title}")
    st.caption(description)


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
            "Please fix the following:\n\n"
            + "\n".join(f"- {_format_error_display(m)}" for m in error.messages),
            icon="⚠️",
        )
    elif isinstance(error, PermissionDenied):
        st.error(f"Not allowed: {_format_error_display(str(error))}", icon="🚫")
    elif isinstance(error, BookingError):
        st.error(_format_error_display(str(error)), icon="⚠️")
    else:
        raise error


def _format_error_display(message: str, display: str | None = None) -> str:
    date_pattern = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")

    def format_iso_date(match: re.Match[str]) -> str:
        try:
            return format_date(match.group())
        except ValueError:
            return match.group()

    message = date_pattern.sub(format_iso_date, message)
    display = display or st.session_state.get(_TIME_FORMAT_KEY, "24-hour")
    if display == "24-hour":
        return message
    pattern = re.compile(r"\b([01]\d|2[0-3]):([0-5]\d)\b")
    return pattern.sub(lambda match: format_time(match.group(), display), message)


def period_picker(connection, key: str) -> DateRange | None:
    """Choose an analytics period. Seeded data is a past semester, so offer it as a preset."""
    today = date.today()
    bounds = reference_service.booking_date_bounds(connection)
    days = config.DEFAULT_ANALYTICS_DAYS
    options = {f"Last {days} days": DateRange(today - timedelta(days=days - 1), today)}
    if bounds:
        first, last = bounds
        options[f"Last {days} days with bookings (to {last:%d/%b/%Y})"] = DateRange(
            max(first, last - timedelta(days=days - 1)), last
        )
        options[f"All bookings ({first:%d/%b/%Y} – {last:%d/%b/%Y})"] = DateRange(first, last)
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
    if isinstance(picked, tuple) and len(picked) == 2:
        st.caption(
            f"Selected range: {format_date(picked[0])} – {format_date(picked[1])}"
        )
    if not isinstance(picked, tuple) or len(picked) != 2:
        st.info("Choose both a start and an end date.")
        return None
    return DateRange(picked[0], picked[1])


def percent(value: float) -> str:
    return f"{value:.1%}"
