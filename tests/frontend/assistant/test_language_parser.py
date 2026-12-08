"""LanguageParser: intents, dates, times, durations, resources and reasons in plain English."""

from datetime import date

import pytest

from frontend.assistant import language_parser as nlu
from frontend.assistant.language_parser import LanguageParser

T = date(2026, 12, 7)  # Monday

@pytest.mark.parametrize("text,intent", [
    ("book a study room tomorrow at 2pm", "book"),
    ("can I reserve computer lab 1 on friday", "book"),
    ("I need a group room next tuesday 10-12", "book"),
    ("cancel my booking 123456", "cancel"),
    ("I don't need the study room tomorrow anymore", "cancel"),
    ("canel my bookng", "cancel"),
    ("show my bookings", "list"),
    ("what bookings do I have next week?", "list"),
    ("what have I got tomorrow", None),
    ("show my cancelled bookings", "list"),
    ("is study room 2 free tomorrow afternoon?", "availability"),
    ("when is the computer lab available on friday", "availability"),
    ("help", "help"),
    ("hello", "greet"),
    ("thanks!", "thanks"),
])
def test_intent(text, intent):
    got = LanguageParser.parse(text, T).intent
    if intent is None:
        assert got in (None, "list")
    else:
        assert got == intent, LanguageParser.parse(text, T).scores

@pytest.mark.parametrize("text,expected", [
    ("tomorrow", date(2026, 12, 8)),
    ("tmrw", date(2026, 12, 8)),
    ("tomorow", date(2026, 12, 8)),
    ("day after tomorrow", date(2026, 12, 9)),
    ("on friday", date(2026, 12, 11)),
    ("next friday", date(2026, 12, 18)),
    ("this wednesday", date(2026, 12, 9)),
    ("12 dec", date(2026, 12, 12)),
    ("15th of december", date(2026, 12, 15)),
    ("jan 5", date(2027, 1, 5)),
    ("14/12", date(2026, 12, 14)),
    ("2026-12-20", date(2026, 12, 20)),
    ("in 3 days", date(2026, 12, 10)),
    ("in two weeks", date(2026, 12, 21)),
])
def test_dates(text, expected):
    assert LanguageParser.parse("book " + text, T).dates[0] == expected

@pytest.mark.parametrize("text,start,end", [
    ("at 2pm", "14:00", None),
    ("at 3", "15:00", None),
    ("at 10", "10:00", None),
    ("2-4pm", "14:00", "16:00"),
    ("from 10 to 12", "10:00", "12:00"),
    ("between 1 and 3pm", "13:00", "15:00"),
    ("10am until noon", "10:00", "12:00"),
    ("11-1pm", "11:00", "13:00"),
    ("14:30 to 16:00", "14:30", "16:00"),
    ("at 2pm for 2 hours", "14:00", "16:00"),
    ("at 9 for an hour and a half", "09:00", "10:30"),
    ("at 1:30pm for 90 minutes", "13:30", "15:00"),
])
def test_times(text, start, end):
    tr = LanguageParser.parse("book study room 1 tomorrow " + text, T).time
    assert (tr.start, tr.end) == (start, end)

def test_room_number_is_not_time():
    tr = LanguageParser.parse("book study room 3 tomorrow", T).time
    assert tr.start is None

def test_code_not_time():
    p = LanguageParser.parse("cancel 048213", T)
    assert p.codes == ["048213"] and p.time.start is None

@pytest.mark.parametrize("text,reason", [
    ("book a room tomorrow at 2 to revise for my exam", "Revise for my exam"),
    ("study room for group project meeting tomorrow", "Group project meeting"),
    ("reason: dissertation writing", "Dissertation writing"),
])
def test_reason(text, reason):
    assert LanguageParser.parse(text, T).reason == reason

RES = [nlu.ResourceRef(i, n, t, d) for i, n, t, d in [
    (1, "Study Room 1", "Study Room", "Applied Sciences"),
    (2, "Study Room 2", "Study Room", "Arts and Humanities"),
    (4, "Computer Lab 1", "Computer Lab", "Engineering"),
    (5, "Computer Lab 2", "Computer Lab", "Health and Life Sciences"),
    (11, "Group-work Space 1", "Group-work Space", "Health and Life Sciences"),
    (7, "Specialist Equipment 1", "Specialist Equipment", "Applied Sciences"),
]]

@pytest.mark.parametrize("text,ids", [
    ("study room 2", [2]),
    ("studdy room two", [2]),
    ("comp lab", [4, 5]),
    ("computer lab 1", [4]),
    ("lab 2", [5]),
    ("group work space 1", [11]),
    ("a group room", [11]),
    ("a study room", [1, 2]),
    ("the 3d printer", [7]),
])
def test_resources(text, ids):
    got, _ = LanguageParser.match_resources(text, RES)
    assert [r.resource_id for r in got] == ids

def test_yes_no():
    assert LanguageParser.is_yes("yes please") and LanguageParser.is_yes("Yep!") and LanguageParser.is_yes("go ahead")
    assert LanguageParser.is_no("no") and LanguageParser.is_no("nope") and not LanguageParser.is_yes("no")
