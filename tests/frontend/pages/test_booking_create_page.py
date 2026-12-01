from features.bookings.booking_service import BookingService
from frontend.pages.booking_create_page import BookingCreatePage
from models.booking_requests import BookingInput


def _booking(app_db, users, day, start="10:00", resource_id=1):
    return BookingService(app_db).create_booking(
        users["student"],
        BookingInput(
            resource_id=resource_id,
            booking_date=day,
            start_time=start,
            end_time=f"{int(start[:2]) + 1:02d}:00",
            reason="Study",
        ),
    )


def test_unowned_busy_intervals_respect_adjacent_owned_bookings():
    assert (
        BookingCreatePage._unowned_intervals([("09:00", "11:00")], [(540, 600), (600, 660)]) == []
    )
    assert BookingCreatePage._unowned_intervals([("09:00", "11:00")], [(540, 600)]) == [
        ("10:00", "11:00")
    ]
