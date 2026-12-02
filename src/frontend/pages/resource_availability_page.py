"""Staff screen: close a resource for a day or take it out of service (T2-05).

People whose advance bookings are affected see suggestions on their dashboard."""

from datetime import date

import pandas as pd
import streamlit as st

from frontend.ui import Ui
from frontend.viewmodels.auth_view_model import AuthViewModel
from frontend.viewmodels.booking_view_model import BookingViewModel
from models.user import User

_ONE_DAY = "Closed on one date"
_OUT_OF_SERVICE = "Out of service until further notice"


class ResourceAvailabilityPage:
    @staticmethod
    def _bookings(count: int) -> str:
        return "1 booking is" if count == 1 else f"{count} bookings are"

    @staticmethod
    def _act(action, message: str) -> None:
        try:
            action()
        except Exception as error:  # noqa: BLE001 - shown to the user
            Ui.show_error(error)
        else:
            Ui.flash(message)
            st.rerun()

    @staticmethod
    def _render_form(view_model: BookingViewModel, user: User) -> None:
        today = date.today()
        with st.container(border=True):
            st.markdown("**Mark a resource unavailable**")
            resource = st.selectbox(
                "Resource *",
                view_model.resources(active_only=True),
                format_func=lambda r: f"{r.name} · {r.resource_type}",
                key="availability_resource",
            )
            kind = st.radio(
                "For how long? *",
                [_ONE_DAY, _OUT_OF_SERVICE],
                horizontal=True,
                key="availability_kind",
            )
            day = reason = None
            if kind == _ONE_DAY:
                col1, col2 = st.columns(2)
                day = col1.date_input(
                    "Date *", value=today, min_value=today, format="DD/MM/YYYY",
                    key="availability_date",
                )
                reason = col2.text_input(
                    "Reason (shown to the people affected)", max_chars=100,
                    key="availability_reason",
                )
            if not st.button(
                "Mark unavailable", type="primary", key="availability_submit",
                icon=":material/block:",
            ):
                return
            try:
                if day is not None:
                    affected = view_model.close_resource_for_day(
                        user, resource.resource_id, day, reason
                    )
                    when = f"closed on {Ui.format_date(day)}"
                else:
                    affected = view_model.take_resource_out_of_service(user, resource.resource_id)
                    when = "out of service"
            except Exception as error:  # noqa: BLE001 - shown to the user
                Ui.show_error(error)
                return
            Ui.flash(
                f"{resource.name} is now {when}. {ResourceAvailabilityPage._bookings(affected)} "
                "affected; the people who made them now see suggestions on their dashboard."
            )
            st.rerun()

    @staticmethod
    def _render_attention(view_model: BookingViewModel, user: User) -> None:
        Ui.section("Bookings needing attention")
        alerts = view_model.all_booking_alerts(user)
        if not alerts:
            st.success("No upcoming bookings are affected.", icon=":material/check_circle:")
            return
        rows = []
        for alert in alerts:
            booking, best = alert.booking, (alert.suggestions[0] if alert.suggestions else None)
            rows.append(
                {
                    "Booking ID": booking.booking_id,
                    "For": f"{booking.attendee_name} ({booking.attendee_id})",
                    "Resource": booking.resource_name,
                    "Date": Ui.format_date(booking.booking_date),
                    "Time": (
                        f"{Ui.format_time(booking.start_time)}–{Ui.format_time(booking.end_time)}"
                    ),
                    "Problem": alert.message,
                    "Best suggestion": (
                        f"{best.resource_name}, {Ui.format_time(best.start_time)}–"
                        f"{Ui.format_time(best.end_time)}"
                        if best
                        else "Nothing free that day"
                    ),
                }
            )
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption(
            "Each person sees these suggestions on their dashboard and can switch in one click."
        )

    @staticmethod
    def _render_unavailable(view_model: BookingViewModel, user: User) -> None:
        Ui.section("Currently unavailable")
        items = view_model.resource_unavailability(user)
        if not items:
            st.caption("Every resource is available.")
            return
        for item in items:
            with st.container(border=True):
                text, button = st.columns([4, 1.4], vertical_alignment="center")
                if item.kind == "closed_date":
                    day = date.fromisoformat(item.closure_date)
                    text.markdown(
                        f"**{item.resource_name}** · closed on {Ui.format_date(day)}"
                        + (f" · {item.reason}" if item.reason else "")
                    )
                    if item.resource_id is not None and button.button(
                        "Reopen", key=f"reopen_{item.resource_id}_{item.closure_date}",
                        width="stretch",
                    ):
                        ResourceAvailabilityPage._act(
                            lambda: view_model.reopen_resource_day(user, item.resource_id, day),
                            f"{item.resource_name} is open again on {Ui.format_date(day)}.",
                        )
                else:
                    text.markdown(f"**{item.resource_name}** · out of service")
                    if button.button(
                        "Back in service", key=f"restore_{item.resource_id}", width="stretch"
                    ):
                        ResourceAvailabilityPage._act(
                            lambda: view_model.return_resource_to_service(user, item.resource_id),
                            f"{item.resource_name} is back in service.",
                        )

    @staticmethod
    def render(api, user: User) -> None:
        Ui.page_header(
            "Resource availability",
            "Close a resource for a day or take it out of service. People whose bookings "
            "are affected see suggestions on their dashboard.",
            icon=":material/event_busy:",
        )
        Ui.show_flash()
        if not AuthViewModel.access_for(user).can_manage_availability:
            st.error("Only Staff can change resource availability.", icon=":material/block:")
            return
        view_model = BookingViewModel(api)
        ResourceAvailabilityPage._render_form(view_model, user)
        ResourceAvailabilityPage._render_attention(view_model, user)
        ResourceAvailabilityPage._render_unavailable(view_model, user)
