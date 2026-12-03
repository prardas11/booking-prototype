from frontend.app import App


def test_student_navigation_excludes_manager_screens(app_db, users):
    pages = App._navigation_pages(app_db, users["student"])
    assert set(pages) == {
        "home", "bookings", "search", "create", "sessions", "manage", "access_requests"
    }


def test_staff_navigation_excludes_manager_screens(app_db, users):
    pages = App._navigation_pages(app_db, users["staff"])
    assert set(pages) == {
        "home", "bookings", "search", "create", "sessions", "manage", "access_requests"
    }


def test_manager_navigation_is_read_only_with_analytics_and_reports(app_db, users):
    pages = App._navigation_pages(app_db, users["manager"])
    assert set(pages) == {
        "home",
        "bookings",
        "search",
        "sessions",
        "manage",
        "access_requests",
        "analytics",
        "reports",
        "retention",
    }
