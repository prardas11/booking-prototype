from datetime import date, timedelta

import pytest

from features.retention.retention_service import RetentionService
from models.date_range import DateRange
from models.errors import PermissionDenied, ValidationError
from repositories.analytics_repository import AnalyticsRepository
from repositories.booking_repository import BookingRepository
from repositories.user_repository import UserRepository

TODAY = date(2026, 12, 1)
OLD = "2025-09-10"  # a Wednesday, more than 12 months before TODAY
RECENT = "2026-09-09"  # a Wednesday, well inside 12 months
NOTICE_DAY = TODAY
LATER = TODAY + timedelta(days=30)


def _book(app_db, user, day=OLD, start="10:00", status="Booked", booked_for=None, resource_id=1):
    repo = BookingRepository(app_db)
    booking_id = repo.insert_booking(
        user_id=user.user_id,
        resource_id=resource_id,
        booking_date=day,
        start_time=start,
        end_time=f"{int(start[:2]) + 1:02d}:00",
        reason="Private reason",
        booked_for_user_id=booked_for.user_id if booked_for else None,
    )
    if status != "Booked":
        app_db.execute(
            "UPDATE bookings SET booking_status_id = "
            "(SELECT booking_status_id FROM booking_statuses WHERE booking_status_text = ?) "
            "WHERE booking_id = ?",
            (status, booking_id),
        )
    repo.insert_audit(user.user_id, "CREATE", booking_id, f"Created {day}")
    app_db.commit()
    return booking_id


@pytest.fixture
def service(app_db):
    return RetentionService(app_db)


def _count(connection, sql, *params):
    return connection.execute(sql, params).fetchone()[0]


def test_cutoff_is_twelve_months_back_and_handles_leap_day():
    assert RetentionService.cutoff_date(date(2026, 12, 1)) == date(2025, 12, 1)
    assert RetentionService.cutoff_date(date(2028, 2, 29)) == date(2027, 2, 28)
    assert RetentionService.cutoff_date(date(2026, 1, 15)) == date(2025, 1, 15)


def test_notices_are_issued_only_to_people_with_due_bookings(app_db, users, service):
    _book(app_db, users["student"])
    _book(app_db, users["other_student"], day=RECENT)

    assert service.issue_notices(TODAY) == 1
    notice = service.pending_notice(users["student"])
    assert notice.booking_count == 1
    assert notice.cutoff_date == date(2025, 12, 1)
    assert notice.reply_by == LATER
    assert service.pending_notice(users["other_student"]) is None


def test_no_second_notice_while_one_is_open(app_db, users, service):
    _book(app_db, users["student"])
    assert service.issue_notices(TODAY) == 1
    assert service.issue_notices(TODAY + timedelta(days=1)) == 0
    assert _count(app_db, "SELECT COUNT(*) FROM retention_notice") == 1


def test_a_booking_is_due_for_the_person_it_is_for(app_db, users, service):
    _book(app_db, users["staff"], booked_for=users["student"])
    service.issue_notices(TODAY)
    assert service.pending_notice(users["student"]).booking_count == 1
    assert service.pending_notice(users["staff"]) is None


def test_only_the_owner_can_reply_with_a_valid_choice(app_db, users, service):
    _book(app_db, users["student"])
    service.issue_notices(TODAY)
    notice = service.pending_notice(users["student"])

    with pytest.raises(PermissionDenied):
        service.respond(users["other_student"], notice.notice_id, "Agree")
    with pytest.raises(ValidationError):
        service.respond(users["student"], notice.notice_id, "Maybe")

    replied = service.respond(users["student"], notice.notice_id, "Opt out", today=TODAY)
    assert replied.response == "Opt out"
    # They may change their mind until the notice is processed.
    assert service.respond(users["student"], notice.notice_id, "Agree").response == "Agree"


def test_reply_after_settlement_is_rejected(app_db, users, service):
    _book(app_db, users["student"])
    service.issue_notices(TODAY)
    notice = service.pending_notice(users["student"])
    service.process_due_notices(LATER)
    assert service.pending_notice(users["student"]) is None
    with pytest.raises(PermissionDenied):
        service.respond(users["student"], notice.notice_id, "Agree")


def test_unanswered_notice_is_left_alone_until_the_reply_window_ends(app_db, users, service):
    booking_id = _book(app_db, users["student"])
    service.issue_notices(TODAY)

    assert service.process_due_notices(LATER - timedelta(days=1)) == (0, 0, 0, 0)
    assert _count(app_db, "SELECT COUNT(*) FROM bookings WHERE booking_id = ?", booking_id) == 1

    assert service.process_due_notices(LATER) == (1, 0, 1, 0)
    assert _count(app_db, "SELECT COUNT(*) FROM bookings WHERE booking_id = ?", booking_id) == 0


@pytest.mark.parametrize("status", ["Booked", "Cancelled", "Attended", "No-show"])
def test_agreeing_deletes_due_bookings_of_any_status_and_their_audit_rows(
    app_db, users, service, status
):
    booking_id = _book(app_db, users["student"], status=status)
    kept = _book(app_db, users["student"], day=RECENT)
    service.issue_notices(TODAY)
    notice = service.pending_notice(users["student"])
    service.respond(users["student"], notice.notice_id, "Agree")

    assert service.process_due_notices(TODAY) == (1, 0, 1, 0)

    assert _count(app_db, "SELECT COUNT(*) FROM bookings WHERE booking_id = ?", booking_id) == 0
    assert _count(app_db, "SELECT COUNT(*) FROM audit_log WHERE booking_id = ?", booking_id) == 0
    assert _count(app_db, "SELECT COUNT(*) FROM booking_resource WHERE booking_id = ?", booking_id) == 0
    assert _count(app_db, "SELECT COUNT(*) FROM bookings WHERE booking_id = ?", kept) == 1


def test_a_settled_notice_no_longer_identifies_the_user(app_db, users, service):
    _book(app_db, users["student"])
    service.issue_notices(TODAY)
    service.process_due_notices(LATER)

    row = app_db.execute("SELECT * FROM retention_notice").fetchone()
    assert row["user_id"] is None
    assert row["outcome"] == "Deleted"
    assert row["response"] is None  # the default applied
    assert row["bookings_affected"] == 1
    assert row["processed_on"] == LATER.isoformat()


def test_opting_out_keeps_the_booking_but_masks_every_personal_link(app_db, users, service):
    student, staff = users["student"], users["staff"]
    booking_id = _book(app_db, staff, booked_for=student, status="Attended")
    BookingRepository(app_db).insert_audit(staff.user_id, "UPDATE", booking_id, "Changed")
    app_db.commit()
    service.issue_notices(TODAY)
    notice = service.pending_notice(student)
    service.respond(student, notice.notice_id, "Opt out")

    assert service.process_due_notices(TODAY) == (0, 1, 0, 1)

    booking = BookingRepository(app_db).fetch_booking(booking_id)
    assert booking.status == "Attended"
    assert booking.reason == "Masked"
    assert booking.department == "Engineering"
    assert booking.course == "Engineering Design"
    real_ids = {student.user_id, staff.user_id}
    assert {booking.user_id, booking.booked_for_user_id}.isdisjoint(real_ids)
    assert booking.user_id != booking.booked_for_user_id
    assert "STU000001" not in (booking.booked_by_id, booking.attendee_id)
    assert "STF000001" not in (booking.booked_by_id, booking.attendee_id)
    assert booking.attendee_name == "Masked student"
    assert booking.booked_by_name == "Masked staff"
    actors = {row["actor_user_id"] for row in BookingRepository(app_db).fetch_audit_rows(booking_id)}
    assert actors and actors.isdisjoint(real_ids)
    # The people themselves, and their accounts, are untouched.
    assert UserRepository(app_db).fetch_user(student.user_id) == student


def test_masked_bookings_still_count_in_analytics_by_department_and_course(
    app_db, users, service
):
    _book(app_db, users["student"])
    period = DateRange(date(2025, 9, 1), date(2025, 9, 30))
    before = AnalyticsRepository(app_db).fetch_analytics_rows(period)
    service.issue_notices(TODAY)
    notice = service.pending_notice(users["student"])
    service.respond(users["student"], notice.notice_id, "Opt out")
    service.process_due_notices(TODAY)

    assert AnalyticsRepository(app_db).fetch_analytics_rows(period) == before


def test_masked_accounts_are_hidden_from_user_lists(app_db, users, service):
    _book(app_db, users["student"])
    service.issue_notices(TODAY)
    notice = service.pending_notice(users["student"])
    service.respond(users["student"], notice.notice_id, "Opt out")
    service.process_due_notices(TODAY)

    assert _count(app_db, "SELECT COUNT(*) FROM users WHERE is_masked = 1") == 1
    repo = UserRepository(app_db)
    assert all("Masked" not in u.display_name for u in repo.fetch_users())
    assert all("Masked" not in u.display_name for u in repo.fetch_demo_users())
    assert repo.fetch_user_by_institutional_id("STU900002") is None


def test_each_masked_booking_gets_its_own_placeholder(app_db, users, service):
    first = _book(app_db, users["student"], start="09:00")
    second = _book(app_db, users["student"], start="11:00")
    service.issue_notices(TODAY)
    notice = service.pending_notice(users["student"])
    service.respond(users["student"], notice.notice_id, "Opt out")
    service.process_due_notices(TODAY)

    repo = BookingRepository(app_db)
    assert repo.fetch_booking(first).user_id != repo.fetch_booking(second).user_id


def test_override_is_cleared_and_normal_delete_rules_still_apply(app_db, users, service):
    _book(app_db, users["student"])
    service.issue_notices(TODAY)
    service.process_due_notices(LATER)
    assert _count(app_db, "SELECT COUNT(*) FROM retention_override") == 0

    booked = _book(app_db, users["student"], day=RECENT)
    with pytest.raises(Exception, match="delete_requires_cancelled"):
        app_db.execute("DELETE FROM bookings WHERE booking_id = ?", (booked,))


def test_a_failure_rolls_the_whole_notice_back(app_db, users, service, monkeypatch):
    first = _book(app_db, users["student"], start="09:00")
    _book(app_db, users["student"], start="11:00")
    service.issue_notices(TODAY)
    notice = service.pending_notice(users["student"])
    service.respond(users["student"], notice.notice_id, "Agree")

    original = service.repository.delete_booking_and_audit
    calls = []

    def flaky(booking_id):
        if calls:
            raise RuntimeError("boom")
        calls.append(booking_id)
        original(booking_id)

    monkeypatch.setattr(service.repository, "delete_booking_and_audit", flaky)
    with pytest.raises(RuntimeError):
        service.process_due_notices(TODAY)

    assert _count(app_db, "SELECT COUNT(*) FROM bookings WHERE booking_id = ?", first) == 1
    assert _count(app_db, "SELECT COUNT(*) FROM retention_override") == 0
    assert service.pending_notice(users["student"]).is_open


def test_run_applies_due_notices_then_notifies_newly_due_people(app_db, users, service):
    _book(app_db, users["student"])
    _book(app_db, users["other_student"], start="12:00")
    service.issue_notices(TODAY)  # both noticed on TODAY

    third = _book(app_db, users["staff"], start="14:00")
    summary = service.run(LATER)

    assert (summary.notices_deleted, summary.bookings_deleted) == (2, 2)
    assert summary.notices_issued == 1
    assert service.pending_notice(users["staff"]).booking_count == 1
    assert _count(app_db, "SELECT COUNT(*) FROM bookings WHERE booking_id = ?", third) == 1
