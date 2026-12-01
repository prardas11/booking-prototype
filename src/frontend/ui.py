"""Small Streamlit helpers shared by the pages. Presentation only."""

import re
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

import streamlit as st

import config
from models.errors import BookingError, PermissionDenied, ValidationError
from models.booking import Booking
from models.date_range import DateRange

_FLASH_KEY = "_flash"
_TIME_FORMAT_KEY = "time_display_format"
_SCHEDULED_SORT = "Booking schedule date"
_CREATED_SORT = "Created on"

ASSETS = Path(__file__).resolve().parent / "assets"
LOGO = ASSETS / "logo.svg"
ICON = ASSETS / "icon.svg"
APP_NAME = "Learning Resource Booking"
ROLE_LABELS = {
    "Student": "Student",
    "Staff": "Staff",
    "Manager": "Learning Resources Manager",
}

# Status colours: text + tinted background, always shown with the status word.
_STATUS_STYLES = {
    "Booked": ("#552D62", "#F1EAF4"),
    "Attended": ("#1F7A4D", "#E4F4EA"),
    "No-show": ("#9A5B00", "#FDF0DC"),
    "Cancelled": ("#665E6B", "#EFECF1"),
}

_CSS = """
<style>
.block-container {padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1240px;}
[data-testid="stDecoration"] {display: none;}
footer {visibility: hidden;}
h1, h2, h3 {letter-spacing: -0.01em;}
[data-testid="stSidebar"] {border-right: 1px solid #E4DCE8;}
[data-testid="stSidebar"] [class*="st-key-sidebar_"] {margin-bottom: -0.7rem;}
[data-testid="stSidebar"] [class*="st-key-sidebar_"] button {justify-content: flex-start;
  padding: .45rem .8rem; min-height: 2.3rem; border-radius: 8px;}
[data-testid="stSidebar"] [class*="st-key-sidebar_"] button[kind="tertiary"]:hover {background: #F4F0F6;}
[data-testid="stSidebar"] [class*="st-key-sidebar_"] button > div {width: 100%; justify-content: flex-start;}
[data-testid="stSidebar"] [class*="st-key-sidebar_"] button > div > span {gap: .55rem;}

.lrb-header {margin-bottom: 1.25rem; padding-bottom: 1rem; border-bottom: 1px solid #E4DCE8;}
.lrb-eyebrow {font-size: .75rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase;
  color: #552D62; margin-bottom: .25rem;}
.lrb-title {font-size: 1.85rem; font-weight: 700; color: #2B2630; line-height: 1.2; margin: 0;}
.lrb-subtitle {color: #665E6B; font-size: .98rem; margin-top: .35rem;}

.lrb-hero {background: linear-gradient(135deg, #3B1F45 0%, #552D62 55%, #6E3D7E 100%);
  color: #fff; border-radius: 16px; padding: 1.75rem 2rem; margin-bottom: 1.5rem;
  box-shadow: 0 10px 30px rgba(59, 31, 69, .18);}
.lrb-hero h1 {color:#fff; font-size: 1.9rem; margin: 0 0 .35rem 0; padding: 0;}
.lrb-hero p {color: rgba(255,255,255,.86); margin: 0; font-size: 1rem;}
.lrb-chip {display:inline-block; background: rgba(255,255,255,.16); color:#fff;
  border: 1px solid rgba(255,255,255,.28); border-radius: 999px; padding: .15rem .7rem;
  font-size: .78rem; font-weight: 600; margin-bottom: .8rem;}

.lrb-kpis {display:grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: .9rem;
  margin: .25rem 0 1.25rem 0;}
.lrb-kpi {background:#fff; border:1px solid #E4DCE8; border-radius: 14px; padding: 1rem 1.15rem;
  box-shadow: 0 1px 2px rgba(16,24,40,.04);}
.lrb-kpi-label {font-size:.78rem; color:#665E6B; font-weight:600; text-transform: uppercase;
  letter-spacing:.04em;}
.lrb-kpi-value {font-size:1.7rem; font-weight:700; color:#2B2630; margin-top:.2rem; line-height:1.15;}
.lrb-kpi-hint {font-size:.82rem; color:#665E6B; margin-top:.25rem;}

.lrb-badge {display:inline-block; border-radius:999px; padding:.12rem .6rem; font-size:.75rem;
  font-weight:600; white-space:nowrap;}
.lrb-date {display:inline-block; min-width:52px; text-align:center; background:#F1EAF4; color:#552D62;
  border-radius:10px; padding:.3rem .2rem; line-height:1.1;}
.lrb-date .d {font-size:1.2rem; font-weight:700;}
.lrb-date .m {font-size:.68rem; font-weight:700; text-transform:uppercase; letter-spacing:.06em;}

.lrb-features {display:grid; gap:.85rem; margin-top:1.25rem;}
.lrb-feature {display:flex; gap:.8rem; align-items:flex-start;}
.lrb-feature-icon {flex:0 0 34px; height:34px; border-radius:9px; background:rgba(255,255,255,.16);
  display:flex; align-items:center; justify-content:center; font-size:1rem;}
.lrb-feature b {color:#fff;}
.lrb-feature span {color: rgba(255,255,255,.8); font-size:.9rem;}

.lrb-user {display:flex; gap:.7rem; align-items:center; padding:.75rem; border:1px solid #E4DCE8;
  border-radius:12px; background:#FAF8FB;}
.lrb-avatar {flex:0 0 40px; height:40px; border-radius:50%; background:#552D62; color:#fff;
  display:flex; align-items:center; justify-content:center; font-weight:700; font-size:.95rem;}
.lrb-user-name {font-weight:600; color:#2B2630; line-height:1.2;}
.lrb-user-meta {font-size:.78rem; color:#665E6B;}
.lrb-section {font-size:1.1rem; font-weight:700; color:#2B2630; margin: 1.2rem 0 .6rem 0;}
</style>
"""

_FEATURES = [
    ("📅", "Book in seconds",
     "Study rooms, computer labs, equipment, support sessions and group spaces."),
    ("🛡️", "No double bookings",
     "Only free times are offered, and every booking is re-checked before it is saved."),
    ("👥", "Built for every role",
     "Students, staff and the Learning Resources team each see what they need."),
    ("📊", "Insight for planning",
     "Utilisation, peak times and pressure weeks, with privacy-safe exports."),
]


class Ui:
    @staticmethod
    def inject_styles() -> None:
        st.html(_CSS)

    @staticmethod
    def hero(title: str, text: str, chip: str = "") -> None:
        st.html(
            '<div class="lrb-hero">'
            + (f'<span class="lrb-chip">{escape(chip)}</span>' if chip else "")
            + f"<h1>{escape(title)}</h1><p>{escape(text)}</p></div>"
        )

    @staticmethod
    def product_panel(title: str, text: str) -> None:
        """The branded product panel shown beside the sign-in and registration forms."""
        features = "".join(
            f'<div class="lrb-feature"><div class="lrb-feature-icon">{icon}</div>'
            f"<div><b>{escape(name)}</b><br><span>{escape(body)}</span></div></div>"
            for icon, name, body in _FEATURES
        )
        st.html(
            '<div class="lrb-hero" style="padding:2.25rem 2.25rem 2rem; min-height: 520px;">'
            '<span class="lrb-chip">University of Warwick · learning resources</span>'
            f"<h1>{escape(title)}</h1><p>{escape(text)}</p>"
            f'<div class="lrb-features">{features}</div></div>'
        )

    @staticmethod
    def kpi_cards(items: list[tuple[str, str, str]]) -> None:
        """Render (label, value, hint) tuples as a responsive row of cards."""
        cards = "".join(
            f'<div class="lrb-kpi"><div class="lrb-kpi-label">{escape(label)}</div>'
            f'<div class="lrb-kpi-value">{escape(value)}</div>'
            + (f'<div class="lrb-kpi-hint">{escape(hint)}</div>' if hint else "")
            + "</div>"
            for label, value, hint in items
        )
        st.html(f'<div class="lrb-kpis">{cards}</div>')

    @staticmethod
    def section(title: str) -> None:
        st.html(f'<div class="lrb-section">{escape(title)}</div>')

    @staticmethod
    def status_badge(status: str) -> str:
        color, background = _STATUS_STYLES.get(status, ("#2B2630", "#EFECF1"))
        return (
            f'<span class="lrb-badge" style="color:{color};background:{background}">'
            f"{escape(status)}</span>"
        )

    @staticmethod
    def status_cell_style(status: str) -> str:
        """CSS for a status cell in a pandas Styler."""
        color, background = _STATUS_STYLES.get(status, ("#2B2630", "#EFECF1"))
        return f"color: {color}; background-color: {background}; font-weight: 600;"

    @staticmethod
    def date_tile(value: str | date) -> str:
        day = date.fromisoformat(value[:10]) if isinstance(value, str) else value
        return f'<div class="lrb-date"><div class="d">{day.day}</div><div class="m">{day:%b}</div></div>'

    @staticmethod
    def initials(name: str) -> str:
        return "".join(part[0] for part in name.split()[:2]).upper() or "?"

    @staticmethod
    def user_card(user) -> None:
        st.html(
            '<div class="lrb-user">'
            f'<div class="lrb-avatar">{escape(Ui.initials(user.display_name))}</div>'
            f'<div><div class="lrb-user-name">{escape(user.display_name)}</div>'
            f'<div class="lrb-user-meta">{escape(ROLE_LABELS.get(user.role, user.role))}<br>'
            f"{escape(user.institutional_id)} · {escape(user.department)}</div></div></div>"
        )

    @staticmethod
    def _window_total(counts: dict[date, int], end: date, days: int) -> int:
        start = end - timedelta(days=days - 1)
        return sum(n for day, n in counts.items() if start <= day <= end)

    @staticmethod
    def _busiest_window(counts: dict[date, int], days: int) -> DateRange | None:
        """The ``days``-long window with the most bookings (latest wins a tie)."""
        if not counts:
            return None
        best_end = max(counts, key=lambda day: (Ui._window_total(counts, day, days), day))
        return DateRange(best_end - timedelta(days=days - 1), best_end)

    @staticmethod
    def period_options(api) -> tuple[dict[str, DateRange | None], int]:
        """Analytics period presets and the index of the default.

        The default is the last 30 days, unless that window holds under a quarter of
        the bookings of the most active 30 days on record (e.g. a past semester).
        """
        today = date.today()
        days = config.DEFAULT_ANALYTICS_DAYS
        counts = api.daily_booking_counts()
        recent = DateRange(today - timedelta(days=days - 1), today)
        options: dict[str, DateRange | None] = {f"Last {days} days": recent}
        default = 0
        busiest = Ui._busiest_window(counts, days)
        if busiest and busiest != recent:
            label = (
                f"Most active {days} days ({Ui.format_date(busiest.start)} – "
                f"{Ui.format_date(busiest.end)})"
            )
            options[label] = busiest
            if Ui._window_total(counts, today, days) * 4 < Ui._window_total(counts, busiest.end, days):
                default = 1
        if counts:
            first, last = min(counts), max(counts)
            options[f"All bookings ({Ui.format_date(first)} – {Ui.format_date(last)})"] = DateRange(first, last)
        options["Custom range"] = None
        return options, default

    @staticmethod
    def default_period(api) -> DateRange:
        options, default = Ui.period_options(api)
        return list(options.values())[default]

    @staticmethod
    def format_date(value: str | date | datetime) -> str:
        if isinstance(value, str):
            value = date.fromisoformat(value[:10])
        return value.strftime("%d/%b/%Y")

    @staticmethod
    def format_time(value: str, display: str | None = None) -> str:
        display = display or st.session_state.get(_TIME_FORMAT_KEY, "24-hour")
        if display == "24-hour":
            return value
        parsed = datetime.strptime(value, "%H:%M")
        hour = parsed.strftime("%I").lstrip("0") or "12"
        return f"{hour}:{parsed:%M} {parsed:%p}"

    @staticmethod
    def booking_category(booking: Booking, today: date | None = None) -> str:
        today = today or date.today()
        if booking.status == "Cancelled":
            return "cancelled"
        if (
            booking.status in ("Attended", "No-show")
            or date.fromisoformat(booking.booking_date) < today
        ):
            return "past"
        if booking.status == "Booked" and date.fromisoformat(booking.booking_date) >= today:
            return "active"
        return "past"

    @staticmethod
    def categorize_bookings(
        bookings: list[Booking], today: date | None = None
    ) -> dict[str, list[Booking]]:
        grouped = {"active": [], "cancelled": [], "past": []}
        for booking in bookings:
            grouped[Ui.booking_category(booking, today)].append(booking)
        return grouped

    @staticmethod
    def sort_bookings(bookings: list[Booking], sort_by: str = _SCHEDULED_SORT) -> list[Booking]:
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

    @staticmethod
    def sort_picker(key: str) -> str:
        return st.selectbox(
            "Sort by",
            [_SCHEDULED_SORT, _CREATED_SORT],
            key=f"{key}_sort",
        )

    @staticmethod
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

    @staticmethod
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
            "search_results_table",
            "manage_booking_lookup",
        ):
            st.session_state.pop(key, None)

    @staticmethod
    def booking_table_header(labels: list[str], widths: list[int]) -> None:
        columns = st.columns(widths)
        for column, label in zip(columns, labels):
            column.markdown(
                f"<span style='color: #552D62; font-weight: 700;'>{escape(label)}</span>",
                unsafe_allow_html=True,
            )

    @staticmethod
    def render_time_preference() -> None:
        st.session_state.setdefault(_TIME_FORMAT_KEY, "24-hour")
        st.selectbox(
            "Time format",
            ["24-hour", "12-hour"],
            key=_TIME_FORMAT_KEY,
        )

    @staticmethod
    def page_header(title: str, description: str, *, icon: str = "", eyebrow: str = "") -> None:
        """Page title block. ``icon`` is kept for callers; the header itself is text-only."""
        st.html(
            '<div class="lrb-header">'
            + (f'<div class="lrb-eyebrow">{escape(eyebrow)}</div>' if eyebrow else "")
            + f'<div class="lrb-title">{escape(title)}</div>'
            + (f'<div class="lrb-subtitle">{escape(description)}</div>' if description else "")
            + "</div>"
        )

    @staticmethod
    def is_dark() -> bool:
        try:
            return st.context.theme.type == "dark"
        except AttributeError:
            return False

    @staticmethod
    def flash(message: str, kind: str = "success") -> None:
        """Show a message after the next rerun."""
        st.session_state[_FLASH_KEY] = (kind, message)

    @staticmethod
    def show_flash() -> None:
        kind, message = st.session_state.pop(_FLASH_KEY, (None, None))
        if kind == "success":
            st.success(message, icon=":material/check_circle:")
        elif kind == "info":
            st.info(message, icon=":material/info:")

    @staticmethod
    def show_error(error: Exception) -> None:
        if isinstance(error, ValidationError):
            st.error(
                "Please fix the following:\n\n"
                + "\n".join(f"- {Ui._format_error_display(m)}" for m in error.messages),
                icon=":material/error:",
            )
        elif isinstance(error, PermissionDenied):
            st.error(f"Not allowed: {Ui._format_error_display(str(error))}", icon=":material/block:")
        elif isinstance(error, BookingError):
            st.error(Ui._format_error_display(str(error)), icon=":material/error:")
        else:
            raise error

    @staticmethod
    def _format_error_display(message: str, display: str | None = None) -> str:
        date_pattern = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")

        def format_iso_date(match: re.Match[str]) -> str:
            try:
                return Ui.format_date(match.group())
            except ValueError:
                return match.group()

        message = date_pattern.sub(format_iso_date, message)
        display = display or st.session_state.get(_TIME_FORMAT_KEY, "24-hour")
        if display == "24-hour":
            return message
        pattern = re.compile(r"\b([01]\d|2[0-3]):([0-5]\d)\b")
        return pattern.sub(lambda match: Ui.format_time(match.group(), display), message)

    @staticmethod
    def period_picker(api, key: str) -> DateRange | None:
        """Choose an analytics period."""
        options, default = Ui.period_options(api)
        labels = list(options)
        choice = st.selectbox("Period", labels, index=default, key=f"{key}_preset")
        if options[choice] is not None:
            return options[choice]

        today = date.today()
        bounds = api.booking_date_bounds()
        start_default, end_default = bounds if bounds else (today - timedelta(days=29), today)
        picked = st.date_input(
            "Custom range (start and end dates)",
            value=(start_default, end_default),
            key=f"{key}_custom",
            format="DD/MM/YYYY",
        )
        if isinstance(picked, tuple) and len(picked) == 2:
            st.caption(f"Selected range: {Ui.format_date(picked[0])} – {Ui.format_date(picked[1])}")
        if not isinstance(picked, tuple) or len(picked) != 2:
            st.info("Choose both a start and an end date.")
            return None
        return DateRange(picked[0], picked[1])

    @staticmethod
    def percent(value: float) -> str:
        return f"{value:.1%}"
