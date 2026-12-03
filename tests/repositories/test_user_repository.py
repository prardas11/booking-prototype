from datetime import date

from features.auth.auth_service import AuthService
from features.retention.retention_service import RetentionService
from repositories.booking_repository import BookingRepository
from repositories.user_repository import UserRepository


def _mask_the_students_booking(app_db, users):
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
    service = RetentionService(app_db)
    service.issue_notices(date(2026, 12, 1))
    notice = service.pending_notice(users["student"])
    service.respond(users["student"], notice.notice_id, "Opt out")
    service.process_due_notices(date(2026, 12, 1))
    return app_db.execute(
        "SELECT user_institutional_id FROM users WHERE is_masked = 1"
    ).fetchone()[0]


def test_masked_placeholders_cannot_be_looked_up_by_institutional_id(app_db, users):
    masked_id = _mask_the_students_booking(app_db, users)

    assert masked_id.startswith("STU9")
    assert UserRepository(app_db).fetch_user_by_institutional_id(masked_id) is None


def test_demo_sign_in_never_resolves_a_masked_placeholder(app_db, users):
    masked_id = _mask_the_students_booking(app_db, users)
    auth = AuthService(app_db)

    assert auth.find_user(masked_id) is None
    assert auth.find_user(masked_id.lower()) is None
    assert auth.find_user("STU000001") == users["student"]
    assert UserRepository(app_db).fetch_demo_user(masked_id) is None
    assert UserRepository(app_db).fetch_demo_user("STU000001") == users["student"]


def test_real_users_are_still_found_after_masking(app_db, users):
    _mask_the_students_booking(app_db, users)
    repo = UserRepository(app_db)
    assert repo.fetch_user_by_institutional_id("STF000001") == users["staff"]
    assert repo.fetch_user(users["student"].user_id) == users["student"]
