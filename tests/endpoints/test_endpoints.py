import pytest

from conftest import STRONG_PASSWORD, booking_input, emailed_code, make_slot
from endpoints.endpoints import Endpoints
from models.booking_requests import BookingFilters, BookingUpdate
from models.date_range import DateRange
from models.errors import PermissionDenied


@pytest.fixture
def api(app_db):
    return Endpoints(connection=app_db)


def test_booking_lifecycle_through_endpoints(api, users, future_weekday):
    student = users["student"]
    booking = api.create_booking(student, booking_input(future_weekday))

    assert api.get_booking(student, booking.booking_id) == booking
    assert [b.booking_id for b in api.search_bookings(student, BookingFilters())] == [
        booking.booking_id
    ]
    assert api.busy_intervals(1, future_weekday) == [("10:00", "11:00")]

    updated = api.update_booking(student, booking.booking_id, BookingUpdate(reason="Changed"))
    assert updated.reason == "Changed"
    assert api.cancel_booking(student, booking.booking_id).status == "Cancelled"


def test_access_flags_follow_roles(api, users):
    assert api.access_for(users["student"]).can_create_booking
    assert not api.access_for(users["student"]).can_view_analytics
    assert api.access_for(users["student"]).can_request_special_resource_access
    assert not api.access_for(users["student"]).can_review_special_resource_access
    assert api.access_for(users["staff"]).can_review_special_resource_access
    assert api.access_for(users["manager"]).can_review_special_resource_access
    assert api.access_for(users["manager"]).can_export


def test_analytics_report_is_manager_only(api, users, future_weekday):
    period = DateRange(future_weekday, future_weekday)
    with pytest.raises(PermissionDenied):
        api.analytics_report(users["student"], period)
    assert api.analytics_report(users["manager"], period).summary["total_bookings"] == 0


def test_demo_accounts_use_mock_login_not_passwords(api, users):
    assert len(api.demo_accounts()) == 4
    for user in users.values():
        assert api.start_sign_in(user.institutional_id, "anything-at-all") is None
        assert api.mock_sign_in(user.institutional_id) == user
        assert api.current_user(user.user_id) == user
    assert api.current_user(None) is None
    assert api.start_sign_in("0000000", "wrong") is None


def test_staff_registers_verifies_email_and_signs_in_with_a_code(api, outbox):

    pending = api.register_account("2345678", "pat.staff@example.org", STRONG_PASSWORD)
    user = api.verify_sign_in_code(pending.challenge_id, emailed_code(outbox[-1]))

    assert user.role == "Staff"
    assert api.current_user(user.user_id) == user
    status = api.directory_status(user)
    assert (status.role, status.active) == ("Staff", True)


def test_new_manager_signs_in_with_google_through_endpoints(api):
    user = api.sign_in_with_identity(
        {
            "iss": "https://accounts.google.com",
            "sub": "g-manager",
            "email": "manager.new@example.org",
            "email_verified": True,
            "name": "New Manager",
        }
    )

    assert user.role == "Manager"
    assert api.current_user(user.user_id) == user


def test_time_helpers():
    assert Endpoints.round_up_to_slot(61) == "01:30"
    assert Endpoints.minutes_from_time("09:30") == 570
    assert Endpoints.time_from_minutes(570) == "09:30"


def test_daily_booking_counts(api, users, future_weekday):
    for start, end in (("10:00", "11:00"), ("12:00", "13:00")):
        api.create_booking(users["student"], booking_input(future_weekday, start, end))
    assert api.daily_booking_counts()[future_weekday] == 2


def test_retention_flow_through_endpoints(api, app_db, users):
    from datetime import date, timedelta

    from repositories.booking_repository import BookingRepository

    BookingRepository(app_db).insert_booking(
        user_id=users["student"].user_id,
        resource_id=1,
        booking_date="2025-09-10",
        start_time="10:00",
        end_time="11:00",
        reason="Study",
        booking_code="100001",
    )
    app_db.commit()
    today = date(2026, 12, 1)

    assert api.retention_notice_for(users["student"]) is None
    assert api.run_retention(today).notices_issued == 1
    notice = api.retention_notice_for(users["student"])
    assert notice.booking_count == 1

    api.reply_to_retention_notice(users["student"], notice.notice_id, "Agree")
    summary = api.run_retention(today + timedelta(days=1))
    assert summary.bookings_deleted == 1
    assert api.retention_notice_for(users["student"]) is None


def test_retention_status_through_endpoints_is_manager_only(api, users):
    assert api.retention_status(users["manager"]).open_notices == 0
    with pytest.raises(PermissionDenied):
        api.retention_status(users["student"])
def test_session_slots_through_endpoints(api, app_db, users, future_weekday):
    from datetime import timedelta

    from models.booking_requests import BookingInput

    slot_id = make_slot(app_db, future_weekday, max_attendees=2)
    later = make_slot(app_db, future_weekday + timedelta(days=7), "13:00", "14:00")
    slot = api.session_slot(slot_id)

    booking = api.create_booking(users["student"], BookingInput.for_slot(slot, "Help"))

    assert booking.slot_id == slot_id
    assert [s.slot_id for s in api.upcoming_session_slots()] == [slot_id, later]
    assert api.session_slot(slot_id).seats_left == 1
    assert [s.slot_id for s in api.session_slots(end_date=future_weekday)] == [slot_id]


def test_unavailable_resource_alerts_through_endpoints(api, app_db, users, future_weekday):
    from conftest import add_resource

    add_resource(app_db, 3, "Study Room 2", "Study Room", 6)
    booking = api.create_booking(users["student"], booking_input(future_weekday))

    assert api.access_for(users["staff"]).can_manage_availability
    assert not api.access_for(users["student"]).can_manage_availability
    assert api.close_resource_for_day(users["staff"], 1, future_weekday, "Maintenance") == 1
    [alert] = api.booking_alerts(users["student"])
    assert len(api.all_booking_alerts(users["staff"])) == 1
    assert [item.kind for item in api.resource_unavailability(users["staff"])] == ["closed_date"]

    moved = api.switch_booking_resource(users["student"], booking.booking_id, alert.suggestions[0])

    assert moved.resource_name == "Study Room 2"
    assert api.booking_alerts(users["student"]) == []
    api.reopen_resource_day(users["staff"], 1, future_weekday)
    assert api.take_resource_out_of_service(users["staff"], 2) == 0
    api.return_resource_to_service(users["staff"], 2)
    assert api.resource_unavailability(users["staff"]) == []
