from endpoints.endpoints import Endpoints
from features.bookings.booking_service import BookingService
from frontend.viewmodels.analytics_view_model import AnalyticsViewModel
from models.booking_requests import BookingInput
from models.date_range import DateRange


def _book(app_db, user, day, start, end):
    return BookingService(app_db).create_booking(
        user,
        BookingInput(resource_id=1, booking_date=day, start_time=start, end_time=end, reason="Study"),
    )


def test_manager_snapshot_summarises_the_period(app_db, users, future_weekday):
    _book(app_db, users["student"], future_weekday, "10:00", "11:00")
    cancelled = _book(app_db, users["other_student"], future_weekday, "12:00", "13:00")
    BookingService(app_db).cancel_booking(users["other_student"], cancelled.booking_id)

    snap = AnalyticsViewModel(Endpoints(connection=app_db)).snapshot(
        users["manager"], DateRange(future_weekday, future_weekday)
    )

    assert snap.total_bookings == 2
    assert snap.active_bookings == 1
    assert snap.cancelled_bookings == 1
    assert snap.cancellation_rate == 0.5
    assert snap.resource_count >= 1
    assert list(snap.top_resources["active_bookings"]) == [1]
