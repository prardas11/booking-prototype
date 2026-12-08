"""Availability-aware booking creation screen."""

from datetime import date, datetime

import streamlit as st

from frontend.ui import Ui
from models.booking import ACTIVE_STATUSES
from models.booking_requests import BookingFilters, BookingInput
from models.session_slot import SessionSlot
from models.user import User
from frontend.viewmodels.auth_view_model import AuthViewModel
from frontend.viewmodels.booking_view_model import BookingViewModel
from frontend.viewmodels.resource_access_view_model import ResourceAccessViewModel

_INDIVIDUAL = "Individual booking (choose your own time)"
_SESSION = "Place in a timetabled session"
_SESSION_TYPE = "Academic Support Session"
_FORM_KEYS = (
    "create_kind",
    "create_resource",
    "create_date",
    "create_start",
    "create_end",
    "create_for",
    "create_reason",
    "session_resource",
    "session_slot",
    "session_for",
    "session_reason",
)


class BookingCreatePage:
    @staticmethod
    def _resource_label(resource, *, unavailable: bool = False) -> str:
        access_status = (
            " · Unavailable — special access required" if unavailable else " · Available"
        )
        return (
            f"{resource.name} · {resource.resource_type} · seats {resource.capacity}"
            f"{access_status}"
        )

    @staticmethod
    def slot_label(slot: SessionSlot) -> str:
        day = date.fromisoformat(slot.session_date)
        places = "Full" if slot.is_full else f"{slot.seats_left} of {slot.max_attendees} places left"
        return (
            f"{day:%a} {Ui.format_date(day)} · "
            f"{Ui.format_time(slot.start_time)}–{Ui.format_time(slot.end_time)} · {places}"
        )

    @staticmethod
    def _booked_for_picker(api, user: User, key: str):
        """Staff can book on behalf of a student (BR-36); everyone else books for themselves."""
        if not AuthViewModel.access_for(user).can_book_for_others:
            return None
        students = BookingViewModel(api).students()
        return st.selectbox(
            "Book for",
            [None, *students],
            format_func=lambda student: (
                "Myself"
                if student is None
                else f"{student.display_name} ({student.institutional_id})"
            ),
            help="Staff can make a booking on behalf of a student.",
            key=key,
        )

    @staticmethod
    def _render_session_create(api, user: User) -> None:
        """Book a place in a timetabled session. The slot fixes resource, date and times."""
        view_model = BookingViewModel(api)
        slots = view_model.upcoming_session_slots()
        if not slots:
            Ui.note("There are no upcoming timetabled sessions to book.", icon=":material/info:")
            return
        by_id = {slot.slot_id: slot for slot in slots}
        with st.container(border=True):
            st.markdown("**Book a place in a session**")
            st.caption(
                "Each place is one seat. A session's resource, date and times come from "
                "the timetable, so they can't be changed here."
            )
            col1, col2 = st.columns(2)
            session_names = list(dict.fromkeys(slot.resource_name for slot in slots))
            session_name = col1.selectbox("Session *", session_names, key="session_resource")
            slot_id = col2.selectbox(
                "Date and time *",
                [slot.slot_id for slot in slots if slot.resource_name == session_name],
                format_func=lambda sid: BookingCreatePage.slot_label(by_id[sid]),
                key="session_slot",
            )
            slot = by_id[slot_id]

            st.markdown("**Session details** (read-only)")
            day = date.fromisoformat(slot.session_date)
            col3, col4, col5, col6 = st.columns(4)
            col3.text_input("Resource", slot.resource_name, disabled=True)
            col4.text_input("Date", f"{day:%a} {Ui.format_date(day)}", disabled=True)
            col5.text_input(
                "Time",
                f"{Ui.format_time(slot.start_time)}–{Ui.format_time(slot.end_time)}",
                disabled=True,
            )
            col6.text_input(
                "Places", f"{slot.seats_left} left of {slot.max_attendees}", disabled=True
            )
            if slot.is_full:
                Ui.note(
                    "This session is full. Choose another date or time; a place may free "
                    "up if someone cancels.",
                    icon=":material/event_busy:",
                )

            booked_for = BookingCreatePage._booked_for_picker(api, user, "session_for")
            reason = st.text_area(
                "Reason for booking *",
                value="Attending the timetabled session",
                max_chars=200,
                key="session_reason",
            )
            submitted = st.button(
                "Book a place",
                type="primary",
                key="session_submit",
                width="stretch",
                icon=":material/event_available:",
            )
        if not submitted:
            return
        try:
            booking = view_model.create_booking(
                user,
                BookingInput.for_slot(slot, reason, booked_for.user_id if booked_for else None),
            )
        except Exception as error:  # noqa: BLE001 - shown to the user
            Ui.show_error(error)
        else:
            BookingCreatePage._remember_success(booking)
            st.rerun()

    @staticmethod
    def _remember_success(booking) -> None:
        st.session_state["create_success"] = {
            "booking_id": booking.booking_id,
            "booking_code": booking.booking_code,
            "resource_name": booking.resource_name,
            "date": Ui.format_date(booking.booking_date),
            "start": Ui.format_time(booking.start_time),
            "end": Ui.format_time(booking.end_time),
        }

    @staticmethod
    def _unowned_intervals(
        busy: list[tuple[str, str]],
        owned_intervals: list[tuple[int, int]],
    ) -> list[tuple[str, str]]:
        result = []
        for start_text, end_text in busy:
            start = BookingViewModel.minutes_from_time(start_text)
            end = BookingViewModel.minutes_from_time(end_text)
            cursor = start
            for owned_start, owned_end in sorted(owned_intervals):
                if owned_end <= cursor or owned_start >= end:
                    continue
                if owned_start > cursor:
                    result.append(
                        (
                            BookingViewModel.time_from_minutes(cursor),
                            BookingViewModel.time_from_minutes(owned_start),
                        )
                    )
                cursor = max(cursor, owned_end)
                if cursor >= end:
                    break
            if cursor < end:
                result.append(
                    (
                        BookingViewModel.time_from_minutes(cursor),
                        BookingViewModel.time_from_minutes(end),
                    )
                )
        return result

    @staticmethod
    def _render_availability(
        api,
        user: User,
        resource_id: int,
        busy: list[tuple[str, str]],
        resource_name: str,
        day: date,
    ) -> None:
        if not busy:
            st.success(
                f"{resource_name} is free all day on {Ui.format_date(day)}.",
                icon=":material/check_circle:",
            )
            return

        Ui.note(
            f"**{resource_name} has booked times on {Ui.format_date(day)}.**",
            icon=":material/event_busy:",
        )
        visible_bookings = [
            booking
            for booking in BookingViewModel(api).search_bookings(
                user,
                BookingFilters(
                    start_date=day,
                    end_date=day,
                    resource_id=resource_id,
                ),
            )
            if booking.status in ACTIVE_STATUSES
        ]
        visible_bookings.sort(key=lambda booking: (booking.start_time, booking.end_time))
        owned_intervals = [
            (
                BookingViewModel.minutes_from_time(booking.start_time),
                BookingViewModel.minutes_from_time(booking.end_time),
            )
            for booking in visible_bookings
            if AuthViewModel.owns_booking(user, booking)
        ]

        for booking in visible_bookings:
            if booking.user_id == user.user_id:
                owner_label = "Booked by you"
            elif booking.attendee_user_id == user.user_id:
                owner_label = "Booked for you"
            else:
                owner_label = "Booked by another user"
            start = Ui.format_time(booking.start_time)
            end = Ui.format_time(booking.end_time)
            with st.container(border=True):
                st.markdown(f"**{owner_label}** · {start}–{end}")
                if AuthViewModel.owns_booking(user, booking):
                    if st.button(
                        f"Manage booking #{booking.booking_id}",
                        key=f"busy_booking_{booking.booking_id}",
                        help="Open this booking in Manage bookings.",
                    ):
                        Ui.navigate_to_booking(
                            booking.booking_id,
                            mode="modify",
                            tab="Active bookings",
                        )

        if user.role == "Student":
            for start, end in BookingCreatePage._unowned_intervals(busy, owned_intervals):
                Ui.note(f"Booked by another user · {Ui.format_time(start)}–{Ui.format_time(end)}")

    @staticmethod
    def _render_summary(resource, booking_date: date, busy, start=None, end=None) -> None:
        if resource.weekday_open and resource.weekend_open:
            days = "every day"
        elif resource.weekend_open:
            days = "weekends"
        else:
            days = "weekdays"
        people = "person" if resource.capacity == 1 else "people"
        with st.container(border=True):
            st.caption("BOOKING SUMMARY")
            st.markdown(
                f"**{resource.name}**  \n"
                f":material/category: {resource.resource_type}  \n"
                f":material/groups: Up to {resource.capacity} {people}  \n"
                f":material/schedule: Open {Ui.format_time(resource.open_time)}–"
                f"{Ui.format_time(resource.close_time)}, {days}  \n"
                f":material/apartment: {resource.department}"
            )
            st.divider()
            st.markdown(
                f":material/calendar_today: **{booking_date:%A} {Ui.format_date(booking_date)}**"
            )
            if start and end:
                minutes = BookingViewModel.minutes_from_time(end) - BookingViewModel.minutes_from_time(start)
                hours, rest = divmod(minutes, 60)
                length = " ".join(
                    part for part in (f"{hours} h" if hours else "", f"{rest} min" if rest else "") if part
                )
                st.markdown(
                    f":material/timer: **{Ui.format_time(start)}–{Ui.format_time(end)}** ({length})"
                )
            if busy:
                st.caption(
                    "Already taken that day: "
                    + ", ".join(f"{Ui.format_time(s)}–{Ui.format_time(e)}" for s, e in busy)
                )
            else:
                st.caption("No other bookings that day.")

    @staticmethod
    def _render_restricted_resource_request(api, user: User, resource, department_option) -> None:
        requests = ResourceAccessViewModel(api).my_requests(user)
        pending = next(
            (
                request
                for request in requests
                if request.department_id == department_option.department_id
                and request.status == "Pending"
            ),
            None,
        )
        with st.container(border=True):
            st.markdown("#### Unavailable — special access required")
            st.caption(
                f"**{resource.name}** is unavailable to your account because it belongs to "
                f"{department_option.department_name}. You cannot book it without access."
            )
            st.caption(
                "Submit an access request for review by Staff or a Learning Resources Manager."
            )
            if pending:
                Ui.note(
                    f"Your request for {department_option.department_name} is pending review.",
                    icon=":material/hourglass_top:",
                )
            elif st.button(
                "Request access",
                key=f"create_access_request_{department_option.department_id}",
                icon=":material/lock_open:",
                type="primary",
            ):
                try:
                    ResourceAccessViewModel(api).request_access(
                        user, department_option.department_id
                    )
                except Exception as error:  # noqa: BLE001 - shown to the user
                    Ui.show_error(error)
                else:
                    Ui.flash(
                        f"Access request submitted for {department_option.department_name}.",
                        "success",
                    )
                    st.rerun()

    @staticmethod
    def render(api, user: User) -> None:
        Ui.page_header(
            "New booking",
            "Choose an available resource and time. Required fields are marked *.",
            icon=":material/add_circle:",
        )
        Ui.show_flash()
        if not AuthViewModel.access_for(user).can_create_booking:
            st.error("Your role cannot create bookings.", icon=":material/block:")
            return

        success = st.session_state.get("create_success")
        if success:
            st.success(f"Booking #{success['booking_id']} created successfully.", icon=":material/check_circle:")
            st.html(Ui.booking_code_badge(success["booking_code"]))
            st.markdown(
                f"**{success['resource_name']}** · {success['date']} · "
                f"{success['start']}–{success['end']}"
            )
            open_booking, create_another = st.columns(2)
            if open_booking.button(
                "View booking",
                icon=":material/visibility:",
                key="created_booking_view",
                width="stretch",
            ):
                Ui.navigate_to_booking(
                    success["booking_id"],
                    mode="view",
                    tab="Active bookings",
                )
            if create_another.button(
                "Create another booking",
                icon=":material/add_circle:",
                key="create_another",
                type="primary",
                width="stretch",
            ):
                st.session_state.pop("create_success", None)
                for key in _FORM_KEYS:
                    st.session_state.pop(key, None)
                st.rerun()
            return

        kind = st.radio(
            "What do you want to book? *",
            [_INDIVIDUAL, _SESSION],
            horizontal=True,
            key="create_kind",
            help="Timetabled sessions have fixed times and a limited number of places.",
        )
        if kind == _SESSION:
            BookingCreatePage._render_session_create(api, user)
            return

        view_model = BookingViewModel(api)
        resources = view_model.resources(active_only=True)
        bookable_resource_ids = {
            resource.resource_id
            for resource in view_model.bookable_resources(user, active_only=True)
        }
        restricted_options = {
            option.department_name: option
            for option in view_model.restricted_resource_access_options(user)
        }
        unavailable_resource_ids = {
            resource.resource_id
            for resource in resources
            if resource.department in restricted_options
            and resource.resource_id not in bookable_resource_ids
        }
        resource = st.selectbox(
            "Resource *",
            resources,
            format_func=lambda item: BookingCreatePage._resource_label(
                item, unavailable=item.resource_id in unavailable_resource_ids
            ),
            key="create_resource",
        )
        if resource.resource_id in unavailable_resource_ids:
            BookingCreatePage._render_restricted_resource_request(
                api, user, resource, restricted_options[resource.department]
            )
            return

        now = datetime.now()
        today = now.date()
        form_col, summary_col = st.columns([1.6, 1], gap="large")
        start = end = None
        with form_col, st.container(border=True):
            st.markdown("**Book a resource**")
            st.caption(
                "Bookings run 08:00–20:00 in 30-minute steps, for 30 minutes to 4 hours, "
                "from today up to six months ahead. Only free times are offered."
            )
            col1, col2 = st.columns(2)
            booking_date = col2.date_input(
                "Date *",
                value=today,
                min_value=today,
                max_value=BookingViewModel.latest_bookable_date(today),
                format="DD/MM/YYYY",
                key="create_date",
            )
            col2.caption(f"Selected date: {Ui.format_date(booking_date)}")
            if resource.resource_type == _SESSION_TYPE:
                st.caption(f"Joining a timetabled session? Choose **{_SESSION}** above.")

            busy = BookingViewModel(api).busy_intervals(resource.resource_id, booking_date)
            closure = BookingViewModel(api).closure_reason(resource.resource_id, booking_date)
            if closure is not None:
                # Staff closed it that day: offer no times rather than refuse at Confirm.
                st.error(
                    f"{resource.name} is closed on {Ui.format_date(booking_date)}"
                    + (f" ({closure})" if closure else "")
                    + ". Choose another date or resource.",
                    icon=":material/event_busy:",
                )
                with summary_col:
                    BookingCreatePage._render_summary(resource, booking_date, busy)
                return
            BookingCreatePage._render_availability(
                api, user, resource.resource_id, busy, resource.name, booking_date
            )
            earliest = None
            if booking_date == today:
                minute = now.hour * 60 + now.minute
                earliest = BookingViewModel.round_up_to_slot(minute)
            starts = BookingViewModel.available_start_times(busy, earliest)
            if not starts:
                st.error(
                    "No free times left on this day. Choose another date or resource.",
                    icon=":material/event_busy:",
                )
                with summary_col:
                    BookingCreatePage._render_summary(resource, booking_date, busy)
                return

            col3, col4 = st.columns(2)
            start = col3.selectbox(
                "Start time *",
                starts,
                key="create_start",
                format_func=Ui.format_time,
            )
            end = col4.selectbox(
                "End time *",
                BookingViewModel.available_end_times(start, busy),
                key="create_end",
                format_func=Ui.format_time,
            )
            booked_for = BookingCreatePage._booked_for_picker(api, user, "create_for")
            reason = st.text_area("Reason for booking *", max_chars=200, key="create_reason")
            submitted = st.button(
                "Confirm booking",
                type="primary",
                key="create_submit",
                width="stretch",
                icon=":material/event_available:",
            )
        with summary_col:
            BookingCreatePage._render_summary(resource, booking_date, busy, start, end)

        if not submitted:
            return

        try:
            booking = BookingViewModel(api).create_booking(
                user,
                BookingInput(
                    resource_id=resource.resource_id,
                    booking_date=booking_date,
                    start_time=start,
                    end_time=end,
                    reason=reason,
                    booked_for_user_id=booked_for.user_id if booked_for else None,
                ),
            )
        except Exception as error:  # noqa: BLE001 - shown to the user
            Ui.show_error(error)
        else:
            BookingCreatePage._remember_success(booking)
            st.rerun()
