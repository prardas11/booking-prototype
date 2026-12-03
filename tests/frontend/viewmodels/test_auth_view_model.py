from frontend.viewmodels.auth_view_model import AuthViewModel


def test_auth_viewmodel_exposes_role_capabilities(users):
    student_access = AuthViewModel.access_for(users["student"])
    staff_access = AuthViewModel.access_for(users["staff"])
    manager_access = AuthViewModel.access_for(users["manager"])

    assert student_access.can_create_booking
    assert not student_access.can_book_for_others
    assert staff_access.can_create_booking
    assert staff_access.can_book_for_others
    assert staff_access.can_record_attendance
    assert manager_access.can_view_analytics
    assert manager_access.can_export
    assert manager_access.can_view_retention
    assert not student_access.can_view_retention
    assert not staff_access.can_view_retention
    assert not manager_access.can_create_booking
