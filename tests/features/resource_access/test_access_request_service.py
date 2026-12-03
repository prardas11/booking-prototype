import pytest

from features.resource_access.access_request_service import AccessRequestService
from features.bookings.reference_service import ReferenceService
from models.errors import BookingError, PermissionDenied
from repositories.resource_repository import ResourceRepository


def _make_engineering_special(app_db, users):
    ResourceRepository(app_db).insert_special_resource_access(1, users["other_student"].user_id)


def test_student_can_request_special_resource_access(app_db, users):
    _make_engineering_special(app_db, users)
    service = AccessRequestService(app_db)

    request = service.request_access(users["student"], 1)

    assert request.status == "Pending"
    assert request.department_name == "Engineering"
    assert [item.request_id for item in service.list_my_requests(users["student"])] == [
        request.request_id
    ]
    assert not ResourceRepository(app_db).student_has_access(users["student"].user_id, 2)


def test_duplicate_pending_request_is_rejected(app_db, users):
    _make_engineering_special(app_db, users)
    service = AccessRequestService(app_db)
    service.request_access(users["student"], 1)

    with pytest.raises(BookingError, match="pending request"):
        service.request_access(users["student"], 1)


def test_student_booking_resources_hide_unlisted_special_departments(app_db, users):
    _make_engineering_special(app_db, users)
    references = ReferenceService(app_db)

    student_resources = references.list_bookable_resources(users["student"], active_only=True)
    allowed_resources = references.list_bookable_resources(
        users["other_student"], active_only=True
    )

    assert "Computer Lab 1" not in {resource.name for resource in student_resources}
    assert "Computer Lab 1" in {resource.name for resource in allowed_resources}
    assert [
        option.department_name
        for option in references.list_restricted_resource_access_options(users["student"])
    ] == ["Engineering"]
    assert references.list_restricted_resource_access_options(users["other_student"]) == []


def test_staff_approval_grants_access_and_records_reviewer(app_db, users):
    _make_engineering_special(app_db, users)
    service = AccessRequestService(app_db)
    request = service.request_access(users["student"], 1)

    reviewed = service.review_request(users["staff"], request.request_id, approve=True)

    assert reviewed.status == "Approved"
    assert ResourceRepository(app_db).student_has_access(users["student"].user_id, 2)
    assert reviewed.reviewer_name == users["staff"].display_name


def test_manager_can_deny_request_without_granting_access(app_db, users):
    _make_engineering_special(app_db, users)
    service = AccessRequestService(app_db)
    request = service.request_access(users["student"], 1)

    reviewed = service.review_request(users["manager"], request.request_id, approve=False)

    assert reviewed.status == "Denied"
    assert not ResourceRepository(app_db).student_has_access(users["student"].user_id, 2)


def test_students_cannot_review_access_requests(app_db, users):
    _make_engineering_special(app_db, users)
    service = AccessRequestService(app_db)
    request = service.request_access(users["student"], 1)

    with pytest.raises(PermissionDenied):
        service.review_request(users["student"], request.request_id, approve=True)


def test_only_students_can_request_access(app_db, users):
    _make_engineering_special(app_db, users)
    service = AccessRequestService(app_db)

    with pytest.raises(PermissionDenied):
        service.request_access(users["staff"], 1)


def test_request_requires_special_department_and_missing_access(app_db, users):
    service = AccessRequestService(app_db)

    with pytest.raises(BookingError, match="not a special resource department"):
        service.request_access(users["student"], 1)

    _make_engineering_special(app_db, users)
    with pytest.raises(BookingError, match="already have access"):
        service.request_access(users["other_student"], 1)
