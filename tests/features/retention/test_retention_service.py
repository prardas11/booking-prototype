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
        booking_code=f"{app_db.execute('SELECT COUNT(*) FROM bookings').fetchone()[0] + 100001}",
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


# ---------------------------------------------------------------- audit rows without a booking


def _audit(app_db, actor, action, changed_at, **columns):
    app_db.execute(
        "INSERT INTO audit_log (actor_user_id, action, change_summary, changed_at, "
        "subject_institutional_id) VALUES (?, ?, ?, ?, ?)",
        (actor.user_id if actor else None, action, "x", changed_at, columns.get("subject")),
    )
    app_db.commit()


def test_old_audit_rows_without_a_booking_are_purged_and_the_rest_kept(app_db, users, service):
    _audit(app_db, users["staff"], "DELETE", "2025-03-01 10:00:00")
    _audit(app_db, None, "LOGIN_FAILED", "2025-03-01 10:00:00", subject="STU000001")
    _audit(app_db, None, "REGISTER", "2025-12-01 23:59:59", subject="STU000002")  # on the cutoff
    _audit(app_db, users["staff"], "DELETE", "2026-06-01 10:00:00")  # recent
    linked = _book(app_db, users["student"], day=RECENT)  # has its own CREATE audit row

    assert service.purge_old_audit_rows(TODAY) == 3

    remaining = app_db.execute("SELECT action, booking_id FROM audit_log ORDER BY id").fetchall()
    assert [(r["action"], r["booking_id"]) for r in remaining] == [
        ("DELETE", None),
        ("CREATE", linked),
    ]


def test_audit_purge_leaves_booking_linked_rows_to_the_booking_outcome(app_db, users, service):
    booking_id = _book(app_db, users["student"])  # old, so its CREATE row is old too
    app_db.execute("UPDATE audit_log SET changed_at = '2025-09-10 09:00:00'")
    app_db.commit()

    assert service.purge_old_audit_rows(TODAY) == 0
    assert _count(app_db, "SELECT COUNT(*) FROM audit_log WHERE booking_id = ?", booking_id) == 1


def test_run_reports_the_purged_audit_rows(app_db, users, service):
    _audit(app_db, users["staff"], "DELETE", "2025-03-01 10:00:00")
    assert service.run(TODAY).audit_rows_purged == 1
    assert service.run(TODAY).audit_rows_purged == 0


# -------------------------------------------- masking slot, course and on-behalf-of bookings


def _slot_booking(app_db, user, slot_id, *, booked_for=None, course_id=None):
    cursor = app_db.execute(
        """
        INSERT INTO bookings (
            user_id, booking_date, start_time, end_time, booking_status_id, booking_reason,
            booked_for_user_id, course_id, slot_id, booking_code
        )
        VALUES (?, '2025-09-10', '14:00', '15:00',
                (SELECT booking_status_id FROM booking_statuses
                 WHERE booking_status_text = 'Attended'),
                'Session', ?, ?, ?,
                (SELECT printf('%06d', COUNT(*) + 200001) FROM bookings))
        """,
        (user.user_id, booked_for.user_id if booked_for else None, course_id, slot_id),
    )
    app_db.execute(
        "INSERT INTO booking_resource (booking_id, resource_id, quantity) VALUES (?, 1, 1)",
        (cursor.lastrowid,),
    )
    BookingRepository(app_db).insert_audit(user.user_id, "CREATE", cursor.lastrowid, "slot")
    app_db.commit()
    return cursor.lastrowid


def _slot(app_db, start="14:00", end="15:00", date_="2025-09-10", capacity=5):
    return app_db.execute(
        "INSERT INTO session_slot (resource_id, session_date, start_time, end_time, "
        "max_attendees) VALUES (1, ?, ?, ?, ?)",
        (date_, start, end, capacity),
    ).lastrowid


def _opt_out_everyone(app_db, service):
    service.issue_notices(TODAY)
    app_db.execute("UPDATE retention_notice SET response = 'Opt out', responded_on = ?", (TODAY.isoformat(),))
    app_db.commit()
    return service.process_due_notices(TODAY)


def test_masking_keeps_slot_attendees_distinct_and_within_the_slot(app_db, users, service):
    slot_id = _slot(app_db)
    first = _slot_booking(app_db, users["student"], slot_id)
    second = _slot_booking(app_db, users["other_student"], slot_id)

    assert _opt_out_everyone(app_db, service) == (0, 2, 0, 2)

    repo = BookingRepository(app_db)
    a, b = repo.fetch_booking(first), repo.fetch_booking(second)
    assert a.slot_id == b.slot_id == slot_id
    assert a.attendee_user_id != b.attendee_user_id
    real = {users["student"].user_id, users["other_student"].user_id}
    assert {a.attendee_user_id, b.attendee_user_id}.isdisjoint(real)


def test_masking_a_course_booking_by_staff_keeps_it_a_course_booking(app_db, users, service):
    slot_id = _slot(app_db)
    booking_id = _slot_booking(app_db, users["staff"], slot_id, course_id=1)

    assert _opt_out_everyone(app_db, service) == (0, 1, 0, 1)

    booking = BookingRepository(app_db).fetch_booking(booking_id)
    assert booking.course_booking is True
    assert booking.booked_by_name == "Masked staff"
    assert booking.user_id != users["staff"].user_id


def test_masking_an_on_behalf_of_booking_keeps_the_booker_a_staff_account(app_db, users, service):
    slot_id = _slot(app_db)
    booking_id = _slot_booking(app_db, users["staff"], slot_id, booked_for=users["student"])

    assert _opt_out_everyone(app_db, service) == (0, 1, 0, 1)

    booking = BookingRepository(app_db).fetch_booking(booking_id)
    roles = {
        row["user_id"]: row["user_type"]
        for row in app_db.execute("SELECT user_id, user_type FROM users")
    }
    assert roles[booking.user_id] == "Staff"
    assert roles[booking.booked_for_user_id] == "Student"
    assert booking.booked_for_user_id != booking.user_id


def test_deleting_slot_and_course_bookings_frees_the_slot(app_db, users, service):
    slot_id = _slot(app_db)
    _slot_booking(app_db, users["student"], slot_id)
    _slot_booking(app_db, users["other_student"], slot_id)

    service.issue_notices(TODAY)
    assert service.process_due_notices(LATER) == (2, 0, 2, 0)
    assert _count(app_db, "SELECT COUNT(*) FROM bookings WHERE slot_id = ?", slot_id) == 0
    assert _count(app_db, "SELECT COUNT(*) FROM session_slot WHERE slot_id = ?", slot_id) == 1


# ---------------------------------------------------------------- Manager status


def test_status_is_for_the_manager_only(app_db, users, service):
    for role in ("student", "other_student", "staff"):
        with pytest.raises(PermissionDenied):
            service.status(users[role], TODAY)
    assert service.status(users["manager"], TODAY).open_notices == 0


def test_status_counts_each_stage_without_naming_anyone(app_db, users, service):
    _book(app_db, users["student"], start="09:00")
    _book(app_db, users["other_student"], start="11:00")
    manager = users["manager"]

    before = service.status(manager, TODAY)
    assert before.due_people_without_notice == 2
    assert before.open_notices == 0
    assert before.next_reply_deadline is None

    service.issue_notices(TODAY)
    _book(app_db, users["staff"], start="13:00")  # becomes due, but not yet notified
    notice = service.pending_notice(users["student"])
    service.respond(users["student"], notice.notice_id, "Opt out", today=TODAY)

    during = service.status(manager, TODAY)
    assert (during.awaiting_reply, during.replied_opt_out, during.replied_agree) == (1, 1, 0)
    assert during.open_notices == 2
    assert during.due_people_without_notice == 1
    assert during.ready_to_process == 1
    assert during.next_reply_deadline == LATER

    after_window = service.status(manager, LATER)
    assert after_window.ready_to_process == 2


def test_status_reports_settled_outcomes_and_masked_accounts(app_db, users, service):
    _book(app_db, users["student"], start="09:00")
    _book(app_db, users["student"], start="11:00")
    _book(app_db, users["other_student"], start="13:00")
    service.issue_notices(TODAY)
    notice = service.pending_notice(users["student"])
    service.respond(users["student"], notice.notice_id, "Opt out", today=TODAY)
    service.process_due_notices(LATER)

    status = service.status(users["manager"], LATER)
    assert (status.notices_masked, status.bookings_masked) == (1, 2)
    assert (status.notices_deleted, status.bookings_deleted) == (1, 1)
    assert status.masked_accounts == 2
    assert status.open_notices == 0
    assert status.last_processed_on == LATER
    assert not hasattr(status, "user_id")
