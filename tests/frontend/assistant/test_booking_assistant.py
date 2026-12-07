"""BookingAssistant: multi-turn conversations against the real Endpoints API."""

from datetime import datetime

import pytest

from endpoints.endpoints import Endpoints
from frontend.assistant.booking_assistant import BookingAssistant, new_state


@pytest.fixture
def chat(app_db, users):
    api = Endpoints(connection=app_db)
    state = new_state()

    def say(text, user=users["student"]):
        return BookingAssistant(api, user, state, now=datetime.now()).respond(text)

    return api, state, say


def _iso(day):
    return day.isoformat()


def test_books_in_one_message_after_confirmation(chat, users, future_weekday):
    api, state, say = chat
    reply = say(f"Book study room 1 on {_iso(future_weekday)} 2-4pm to revise for my exam")
    assert state["await"] == "confirm"
    assert "Study Room 1" in reply.text and "2pm-4pm" in reply.text
    assert api.search_bookings(users["student"]) == []  # nothing saved before "yes"

    reply = say("yes")

    assert reply.changed
    [booking] = api.search_bookings(users["student"])
    assert (booking.start_time, booking.end_time) == ("14:00", "16:00")
    assert booking.reason == "Revise for my exam"
    assert booking.booking_code in reply.text


def test_asks_for_missing_details_one_at_a_time(chat, future_weekday):
    _api, state, say = chat
    say("I'd like to book a room")
    assert state["await"] in ("date", "resource")
    if state["await"] == "resource":
        say("a study room")
    say(_iso(future_weekday))
    assert state["await"] == "time"
    say("at 11")
    assert state["await"] == "reason"
    say("coursework")
    assert state["await"] == "confirm"
    reply = say("make it 2 hours")
    assert "11am-1pm" in reply.text
    reply = say("make it an hour later")
    assert "12pm-2pm" in reply.text
    assert say("yep").changed


def test_declining_changes_nothing(chat, users, future_weekday):
    api, state, say = chat
    say(f"reserve study room 1 on {_iso(future_weekday)} at 3pm for team meeting")
    reply = say("no")
    assert "haven't changed anything" in reply.text
    assert api.search_bookings(users["student"]) == []
    assert state["mode"] is None


def test_clash_offers_free_alternatives(chat, future_weekday):
    _api, state, say = chat
    say(f"book study room 1 on {_iso(future_weekday)} 10-12 for revision")
    say("yes")
    reply = say(f"book study room 1 on {_iso(future_weekday)} 10-12 for revision")
    assert state["await"] == "pick" and "already booked" in reply.text
    say("option 1")
    assert state["await"] == "confirm"


def test_lists_then_cancels_by_position_and_code(chat, users, future_weekday):
    api, state, say = chat
    say(f"book study room 1 on {_iso(future_weekday)} 9-10 for lab work")
    say("yes")
    say(f"book study room 1 on {_iso(future_weekday)} 15:00-16:00 for lab work")
    say("yes")

    listing = say("show my upcoming bookings")
    assert "upcoming bookings (2)" in listing.text

    say("cancel the second one")
    assert state["await"] == "confirm"
    assert say("yes please").changed
    statuses = sorted(b.status for b in api.search_bookings(users["student"]))
    assert statuses == ["Booked", "Cancelled"]

    remaining = next(b for b in api.search_bookings(users["student"]) if b.status == "Booked")
    say(f"cancel {remaining.booking_code}")
    assert say("yes").changed


def test_backend_rules_are_reported_not_bypassed(chat, users, future_weekday):
    _api, state, say = chat
    reply = say(f"book study room 1 on {_iso(future_weekday)} at 7pm for 3 hours to study")
    assert "open" in reply.text.lower()  # closes at 8pm
    say("start over")
    reply = say("book a room yesterday at 2pm")
    assert "past" in reply.text


def test_managers_cannot_book_through_the_assistant(chat, users, future_weekday):
    _api, _state, say = chat
    reply = say(f"book study room 1 on {_iso(future_weekday)} at 10", user=users["manager"])
    assert "can't create bookings" in reply.text


def test_help_availability_and_fallback(chat, future_weekday):
    _api, _state, say = chat
    assert "Study Room 1" in say(f"is study room 1 free on {_iso(future_weekday)}?").text
    assert "book" in say("help").text.lower()
    assert "didn't quite" in say("blah blah").text
