"""Dialogue manager: turns parsed English into calls on the app's real ``Endpoints`` API.

It keeps a small state dict between messages (so "tomorrow at 3" can follow "book a
study room"), always asks before it books or cancels, and lets the backend enforce
every business rule: any ``ValidationError``/``BookingError``/``PermissionDenied`` is
shown to the user as a reply.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import config
from frontend.assistant import language_parser as nlu
from models.booking import Booking
from models.booking_requests import BookingFilters, BookingInput
from models.errors import BookingError, PermissionDenied, ValidationError

_SESSION_TYPE = "Academic Support Session"
_DEFAULT_MINUTES = 60
_PARTS = {"morning": ("08:00", "12:00"), "afternoon": ("12:00", "17:00"), "evening": ("17:00", "20:00")}


@dataclass
class Reply:
    text: str
    suggestions: list[str] = field(default_factory=list)
    changed: bool = False  # True when a booking was created or cancelled


def new_state() -> dict:
    return {"mode": None, "await": None, "slots": {}, "last_list": [], "options": []}


def _minutes(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _nice_date(d: date | str, today: date) -> str:
    d = date.fromisoformat(d) if isinstance(d, str) else d
    if d == today:
        return f"today ({d:%a %d %b})"
    if d == today + timedelta(days=1):
        return f"tomorrow ({d:%a %d %b})"
    return f"{d:%A %d %B %Y}" if d.year != today.year else f"{d:%A %d %B}"


def _nice_time(t: str) -> str:
    h, m = map(int, t.split(":"))
    suffix = "am" if h < 12 else "pm"
    h12 = h % 12 or 12
    return f"{h12}{suffix}" if m == 0 else f"{h12}:{m:02d}{suffix}"


def _error_text(error: Exception) -> str:
    if isinstance(error, ValidationError):
        return "The booking system said:\n" + "\n".join(f"- {m}" for m in error.messages)
    if isinstance(error, PermissionDenied):
        return f"You're not allowed to do that: {error}"
    return str(error)


class BookingAssistant:
    def __init__(self, api, user, state: dict, now: datetime | None = None) -> None:
        self.api = api
        self.user = user
        self.state = state
        self.now = now or datetime.now()
        self.today = self.now.date()

    # ------------------------------------------------------------ entry

    def respond(self, message: str) -> Reply:
        text = message.strip()
        if not text:
            return Reply("Type a request, for example *book a study room tomorrow at 2pm*.")
        p = nlu.parse(text, self.today)
        st = self.state

        if p.clean in {"reset", "start over", "restart", "clear"}:
            self.state.update(new_state())
            return Reply("Okay, starting fresh. What would you like to do?", self._starter_chips())

        # A pending yes/no question takes priority.
        if st["await"] == "confirm":
            if p.yes and not self._strong_new_intent(p, st["mode"]):
                return self._do_confirmed()
            if p.no and not self._has_booking_details(p):
                mode = st["mode"]
                self.state.update(new_state() | {"last_list": st["last_list"]})
                return Reply(
                    "No problem, I haven't changed anything."
                    + (" Want a different time or room?" if mode == "book" else ""),
                    self._starter_chips(),
                )
            # Otherwise treat it as an edit to the pending request ("make it 4pm instead").

        if st["await"] == "pick" and st["options"]:
            chosen = self._pick_option(p)
            if chosen is not None:
                return self._after_pick(chosen)

        if st["await"] == "reason" and not self._strong_new_intent(p, "book"):
            if not p.no and (p.reason or not self._has_booking_details(p)):
                reason = p.reason or text.strip()
                st["slots"]["reason"] = reason[:config.REASON_MAX_LENGTH]
                return self._continue_booking(p, skip_merge=True)

        intent = p.intent
        if st["mode"] and not self._strong_new_intent(p, st["mode"]):
            intent = st["mode"]
        if intent is None and self._has_booking_details(p):
            intent = "book"
        if intent is None:
            if p.yes or p.no:
                return Reply("There's nothing waiting for a yes or no right now. "
                             "What would you like to do?", self._starter_chips())
            return self._fallback()

        if intent != st["mode"]:
            last = st["last_list"]
            self.state.update(new_state())
            st = self.state
            st["last_list"] = last

        handler = {
            "book": self._continue_booking,
            "cancel": self._handle_cancel,
            "list": self._handle_list,
            "availability": self._handle_availability,
            "help": lambda _p: self._help(),
            "greet": lambda _p: Reply(
                f"Hi {self.user.display_name.split()[0]}! I can book rooms, cancel bookings and "
                "show what you have coming up. What do you need?", self._starter_chips()),
            "thanks": lambda _p: Reply("You're welcome! Anything else?", self._starter_chips()),
        }[intent]
        return handler(p)

    # ------------------------------------------------------- helpers

    @staticmethod
    def _strong_new_intent(p: nlu.Parsed, current: str | None) -> bool:
        if p.intent is None or p.intent == current:
            return False
        if p.intent in ("thanks", "greet") and current:
            return False
        return p.scores.get(p.intent, 0) >= 3

    @staticmethod
    def _has_booking_details(p: nlu.Parsed) -> bool:
        return bool(p.dates or p.time.start or p.time.duration)

    def _resources(self) -> list[nlu.ResourceRef]:
        return [
            nlu.ResourceRef(r.resource_id, r.name, r.resource_type, r.department)
            for r in self.api.bookable_resources(self.user, active_only=True)
        ]

    def _all_resources(self) -> list[nlu.ResourceRef]:
        return [
            nlu.ResourceRef(r.resource_id, r.name, r.resource_type, r.department)
            for r in self.api.resources(active_only=True)
        ]

    def _starter_chips(self) -> list[str]:
        chips = ["Show my upcoming bookings", "Book a study room tomorrow at 2pm"]
        if self.state.get("last_list"):
            chips.append("Cancel the first one")
        else:
            chips.append("Cancel a booking")
        return chips

    def _fallback(self) -> Reply:
        return Reply(
            "Sorry, I didn't quite get that. I can:\n"
            "- **book** a room: *book computer lab 2 on friday 10-12 for coursework*\n"
            "- **cancel**: *cancel my booking 482193* or *cancel tomorrow's study room*\n"
            "- **show** bookings: *what have I got next week?*\n"
            "- **check** availability: *is group space 1 free tomorrow afternoon?*",
            self._starter_chips(),
        )

    def _help(self) -> Reply:
        return Reply(
            "Here's what I understand, in plain English:\n\n"
            "| You say | I do |\n|---|---|\n"
            "| *Book a study room tomorrow 2-4pm to revise* | Finds a free room and books it after you confirm |\n"
            "| *Reserve computer lab 1 next Tuesday at 10 for 2 hours* | Books that exact lab |\n"
            "| *Show my bookings* / *what's on next week?* | Lists your bookings |\n"
            "| *Show my cancelled bookings* | Lists cancelled ones |\n"
            "| *Cancel 482193* / *cancel the second one* | Cancels after you confirm |\n"
            "| *Is group space 2 free on Friday?* | Shows free times |\n\n"
            f"Rooms open {_nice_time(config.OPENING_TIME)}-{_nice_time(config.CLOSING_TIME)}, "
            f"bookings last {config.MIN_BOOKING_MINUTES} min to {config.MAX_BOOKING_MINUTES // 60} hours "
            f"in {config.SLOT_MINUTES}-minute steps. Say **start over** at any time.",
            self._starter_chips(),
        )

    def _my_bookings(self, filters: BookingFilters | None = None) -> list[Booking]:
        found = self.api.search_bookings(self.user, filters or BookingFilters())
        uid = self.user.user_id
        return [b for b in found if b.user_id == uid or b.attendee_user_id == uid]

    def _is_upcoming(self, b: Booking) -> bool:
        d = date.fromisoformat(b.booking_date)
        return d > self.today or (d == self.today and b.end_time > self.now.strftime("%H:%M"))

    def _booking_line(self, i: int, b: Booking) -> str:
        return (
            f"| {i} | {_nice_date(b.booking_date, self.today)} | "
            f"{_nice_time(b.start_time)}-{_nice_time(b.end_time)} | {b.resource_name} | "
            f"{b.status} | `{b.booking_code}` |"
        )

    def _table(self, bookings: list[Booking]) -> str:
        rows = ["| # | Date | Time | Resource | Status | Code |", "|---|---|---|---|---|---|"]
        rows += [self._booking_line(i, b) for i, b in enumerate(bookings, 1)]
        return "\n".join(rows)

    # --------------------------------------------------------- listing

    def _handle_list(self, p: nlu.Parsed) -> Reply:
        filters = {}
        if p.date_range:
            filters["start_date"], filters["end_date"] = p.date_range
        elif p.dates:
            filters["start_date"] = filters["end_date"] = p.dates[0]
        if p.status == "Cancelled":
            filters["status"] = "Cancelled"
        matched, _ = nlu.match_resources(p.clean, self._all_resources())
        bookings = self._my_bookings(BookingFilters(**filters))
        if matched:
            ids = {r.resource_id for r in matched}
            bookings = [b for b in bookings if b.resource_id in ids]
        label = "your bookings"
        if p.status == "Cancelled":
            label = "your cancelled bookings"
        elif p.status == "past":
            bookings = [b for b in bookings if not self._is_upcoming(b)]
            label = "your past bookings"
        elif p.status == "all" or filters.get("start_date"):
            pass
        else:
            bookings = [b for b in bookings if self._is_upcoming(b) and b.status == "Booked"]
            label = "your upcoming bookings"
        bookings.sort(key=lambda b: (b.booking_date, b.start_time),
                      reverse=p.status == "past")
        if filters.get("start_date"):
            s, e = filters["start_date"], filters["end_date"]
            label += f" on {_nice_date(s, self.today)}" if s == e else (
                f" from {s:%a %d %b} to {e:%a %d %b}")
        if not bookings:
            self.state["last_list"] = []
            return Reply(f"You have no {label.removeprefix('your ')}.",
                         ["Book a study room tomorrow at 2pm", "Show all my bookings"])
        shown = bookings[:15]
        self.state["last_list"] = [b.booking_id for b in shown]
        more = f"\n\n…and {len(bookings) - 15} more." if len(bookings) > 15 else ""
        chips = ["Cancel the first one"] if any(b.status == "Booked" for b in shown) else []
        return Reply(
            f"{label[0].upper()}{label[1:]} ({len(bookings)}):\n\n"
            f"{self._table(shown)}{more}",
            chips + ["Book another room"],
        )

    # ---------------------------------------------------- availability

    def _free_ranges(self, resource_id: int, day: date) -> list[tuple[str, str]]:
        busy = self.api.busy_intervals(resource_id, day)
        earliest = None
        if day == self.today:
            earliest = self.api.round_up_to_slot(self.now.hour * 60 + self.now.minute)
        starts = self.api.available_start_times(busy, earliest)
        ranges: list[list[int]] = []
        for s in starts:
            m = _minutes(s)
            if ranges and ranges[-1][1] == m:
                ranges[-1][1] = m + config.SLOT_MINUTES
            else:
                ranges.append([m, m + config.SLOT_MINUTES])
        return [(_hhmm(a), _hhmm(b)) for a, b in ranges]

    def _handle_availability(self, p: nlu.Parsed) -> Reply:
        resources = self._resources()
        matched, rtype = nlu.match_resources(p.clean, resources)
        day = p.dates[0] if p.dates else self.today
        if not matched:
            return Reply(
                "Which kind of space should I check? For example *study room*, *computer lab*, "
                "*group-work space* or *specialist equipment*.",
                [f"Is a study room free {day:%A}?", f"Is a computer lab free {day:%A}?"],
            )
        if rtype == _SESSION_TYPE:
            return Reply("Academic support sessions are timetabled. See the **Sessions** page.")
        window = _PARTS.get(p.part_of_day or "")
        lines = []
        for r in matched[:6]:
            ranges = self._free_ranges(r.resource_id, day)
            if p.time.start:
                end = p.time.end or _hhmm(_minutes(p.time.start) + _DEFAULT_MINUTES)
                ok = any(a <= p.time.start and end <= b for a, b in ranges)
                lines.append(f"- **{r.name}**: {'free' if ok else 'not free'} "
                             f"{_nice_time(p.time.start)}-{_nice_time(end)}")
                continue
            if window:
                ranges = [(max(a, window[0]), min(b, window[1])) for a, b in ranges
                          if a < window[1] and b > window[0]]
            text = ", ".join(f"{_nice_time(a)}-{_nice_time(b)}" for a, b in ranges) or "fully booked"
            lines.append(f"- **{r.name}**: {text}")
        when = _nice_date(day, self.today) + (f" ({p.part_of_day})" if window else "")
        chip_time = p.time.start or "10:00"
        return Reply(
            f"Availability for {when}:\n" + "\n".join(lines),
            [f"Book {matched[0].name} {day:%d %b} at {_nice_time(chip_time)}"],
        )

    # --------------------------------------------------------- booking

    def _merge(self, p: nlu.Parsed) -> None:
        s = self.state["slots"]
        resources = self._resources()
        matched, rtype = nlu.match_resources(p.clean, resources)
        if not matched:
            # Named something they may not book (restricted department)?
            other, _ = nlu.match_resources(p.clean, self._all_resources())
            if other and len(other) == 1:
                s["blocked"] = other[0].name
        if matched:
            s["candidates"] = [r.resource_id for r in matched]
            s["rtype"] = rtype
            s.pop("resource_id", None)
            if len(matched) == 1:
                s["resource_id"] = matched[0].resource_id
        if p.dates:
            s["date"] = p.dates[0].isoformat()
        shift = re.search(
            r"\b(?:(an?|half an|\d+(?:\.\d+)?|one|two|three) )?(hours?|minutes) (later|earlier)\b",
            p.clean,
        )
        if shift and s.get("start") and not p.time.start:
            amount = shift.group(1) or "an"
            n = {"a": 1, "an": 1, "half an": 0.5, "one": 1, "two": 2, "three": 3}.get(amount)
            n = float(amount) if n is None else n
            delta = int(n * (60 if shift.group(2).startswith("hour") else 1))
            delta = -delta if shift.group(3) == "earlier" else delta
            s["start"] = _hhmm(_minutes(s["start"]) + delta)
            if s.get("end"):
                s["end"] = _hhmm(_minutes(s["end"]) + delta)
            p.time.duration = None
        if p.time.start:
            s["start"] = p.time.start
            s["end"] = p.time.end
            s.pop("auto_end", None)
        elif p.time.duration and s.get("start"):
            s["end"] = _hhmm(_minutes(s["start"]) + p.time.duration)
            s.pop("auto_end", None)
        if p.time.duration:
            s["duration"] = p.time.duration
        if p.part_of_day:
            s["part"] = p.part_of_day
        if p.reason:
            s["reason"] = p.reason[:config.REASON_MAX_LENGTH]

    def _continue_booking(self, p: nlu.Parsed, skip_merge: bool = False) -> Reply:
        st = self.state
        st["mode"] = "book"
        if not skip_merge:
            self._merge(p)
        s = st["slots"]
        if not self.api.access_for(self.user).can_create_booking:
            st.update(new_state())
            return Reply("Your role can't create bookings.")

        # 1. What to book
        if not s.get("candidates"):
            st["await"] = "resource"
            if s.pop("blocked", None):
                return Reply("You don't have access to that resource (it's restricted to its "
                             "department). You can ask for access on the **Request access** page, "
                             "or pick another space.", self._type_chips())
            return Reply("What would you like to book?", self._type_chips())
        if s.get("rtype") == _SESSION_TYPE:
            st.update(new_state())
            return Reply("Academic support sessions are timetabled, so places are taken on the "
                         "**Sessions** / **New booking** page rather than here.")

        # 2. When
        if not s.get("date"):
            st["await"] = "date"
            return Reply(f"Which day would you like the {self._what(s)}?",
                         ["Today", "Tomorrow", f"Next {(self.today + timedelta(days=7)):%A}"])
        day = date.fromisoformat(s["date"])
        if day < self.today:
            s.pop("date")
            st["await"] = "date"
            return Reply(f"{_nice_date(day, self.today)} is in the past. Which day instead?",
                         ["Today", "Tomorrow"])
        latest = self.api.latest_bookable_date(self.today)
        if day > latest:
            s.pop("date")
            st["await"] = "date"
            return Reply(f"Bookings can only be made up to {latest:%d %B %Y}. Pick an earlier day.")

        # 3. What time
        if not s.get("start"):
            return self._ask_time(s, day)
        start_m = nlu._round_slot(_minutes(s["start"]), config.SLOT_MINUTES)
        if _minutes(s["start"]) != start_m:
            s["start"] = _hhmm(start_m)
        if not s.get("end"):
            dur = s.get("duration") or _DEFAULT_MINUTES
            s["end"] = _hhmm(start_m + dur)
            s["auto_end"] = not s.get("duration")
        end_m = nlu._round_slot(_minutes(s["end"]), config.SLOT_MINUTES)
        s["end"] = _hhmm(end_m)
        problem = self._time_problem(start_m, end_m, day)
        if problem:
            s.pop("start", None)
            s.pop("end", None)
            st["await"] = "time"
            return Reply(problem, self._time_chips(s, day))

        # 4. Which exact resource is free then
        resource_id = self._free_resource(s, day)
        if resource_id is None:
            return self._suggest_alternatives(s, day)
        s["resource_id"] = resource_id

        # 5. Why
        if not s.get("reason"):
            st["await"] = "reason"
            return Reply(
                f"Got it: **{self._name(resource_id)}**, {_nice_date(day, self.today)}, "
                f"{_nice_time(s['start'])}-{_nice_time(s['end'])}. "
                "What's the booking for? (one short line, e.g. *group project meeting*)",
                ["Revision", "Group project meeting", "Coursework"],
            )

        # 6. Confirm
        st["await"] = "confirm"
        auto = " (I assumed 1 hour; say *make it 2 hours* to change)" if s.get("auto_end") else ""
        return Reply(
            "Please confirm this booking:\n\n"
            f"- **Resource:** {self._name(resource_id)}\n"
            f"- **Date:** {_nice_date(day, self.today)}\n"
            f"- **Time:** {_nice_time(s['start'])}-{_nice_time(s['end'])}{auto}\n"
            f"- **Reason:** {s['reason']}\n\nShall I book it?",
            ["Yes, book it", "No", "Make it an hour later"],
        )

    def _what(self, s: dict) -> str:
        if s.get("resource_id"):
            return self._name(s["resource_id"])
        return (s.get("rtype") or "room").lower()

    def _name(self, resource_id: int) -> str:
        for r in self._all_resources():
            if r.resource_id == resource_id:
                return r.name
        return f"resource {resource_id}"

    def _type_chips(self) -> list[str]:
        types = sorted({r.resource_type for r in self._resources()} - {_SESSION_TYPE})
        return [f"A {t.lower()}" for t in types][:4]

    def _time_problem(self, start: int, end: int, day: date) -> str | None:
        open_m, close_m = _minutes(config.OPENING_TIME), _minutes(config.CLOSING_TIME)
        if end <= start:
            return "The end time has to be after the start time. What time works?"
        if start < open_m or end > close_m:
            return (f"Rooms are open {_nice_time(config.OPENING_TIME)} to "
                    f"{_nice_time(config.CLOSING_TIME)}. What time would you like instead?")
        if end - start > config.MAX_BOOKING_MINUTES:
            return f"Bookings can be at most {config.MAX_BOOKING_MINUTES // 60} hours. Pick a shorter time."
        if day == self.today and start < self.now.hour * 60 + self.now.minute:
            return "That time has already passed today. Pick a later time."
        return None

    def _fits(self, resource_id: int, day: date, start: str, end: str) -> bool:
        busy = self.api.busy_intervals(resource_id, day)
        s, e = _minutes(start), _minutes(end)
        return not any(s < _minutes(b) and e > _minutes(a) for a, b in busy)

    def _free_resource(self, s: dict, day: date) -> int | None:
        ids = [s["resource_id"]] if s.get("resource_id") else s["candidates"]
        for rid in ids:
            if self._fits(rid, day, s["start"], s["end"]):
                return rid
        return None

    def _suggest_alternatives(self, s: dict, day: date) -> Reply:
        st = self.state
        wanted = s.get("resource_id")
        dur = _minutes(s["end"]) - _minutes(s["start"])
        others = [rid for rid in s["candidates"] if rid != wanted]
        if wanted and s.get("rtype"):
            others = [r.resource_id for r in self._resources()
                      if r.resource_type == s["rtype"] and r.resource_id != wanted]
        free_other = [rid for rid in others if self._fits(rid, day, s["start"], s["end"])]
        options: list[dict] = []
        for rid in free_other[:2]:
            options.append({"resource_id": rid, "start": s["start"], "end": s["end"]})
        # Nearest free start on the wanted resource (or the first candidate).
        target = wanted or s["candidates"][0]
        base = _minutes(s["start"])
        for a, b in sorted(self._free_ranges(target, day),
                           key=lambda r: abs(_minutes(r[0]) - base)):
            a_m, b_m = _minutes(a), _minutes(b)
            start = min(max(a_m, base - dur), b_m - dur) if b_m - a_m >= dur else None
            if start is not None and start >= a_m:
                options.append({"resource_id": target, "start": _hhmm(start), "end": _hhmm(start + dur)})
            if len(options) >= 4:
                break
        what = self._name(wanted) if wanted else f"{s['rtype'].lower()}s"
        when = f"{_nice_time(s['start'])}-{_nice_time(s['end'])} {_nice_date(day, self.today)}"
        if not options:
            s.pop("start", None)
            s.pop("end", None)
            st["await"] = "date"
            return Reply(f"Sorry, {what} {'is' if wanted else 'are'} fully booked {_nice_date(day, self.today)}. "
                         "Try another day?", ["Tomorrow", f"Next {(day + timedelta(days=7)):%A}"])
        st["options"] = options
        st["await"] = "pick"
        lines = [f"{i}. {self._name(o['resource_id'])}, {_nice_time(o['start'])}-{_nice_time(o['end'])}"
                 for i, o in enumerate(options, 1)]
        return Reply(
            f"{what.capitalize() if not wanted else what} {'is' if wanted else 'are'} already booked "
            f"{when}. Free options:\n\n" + "\n".join(lines) + "\n\nPick one, or give another time.",
            [f"Option {i}" for i in range(1, len(options) + 1)],
        )

    def _ask_time(self, s: dict, day: date) -> Reply:
        self.state["await"] = "time"
        return Reply(
            f"What time on {_nice_date(day, self.today)}? "
            "(e.g. *2pm*, *10-12*, *at 3 for 2 hours*)",
            self._time_chips(s, day),
        )

    def _time_chips(self, s: dict, day: date) -> list[str]:
        rid = s.get("resource_id") or (s.get("candidates") or [None])[0]
        if rid is None:
            return []
        window = _PARTS.get(s.get("part") or "")
        lo, hi = window or (config.OPENING_TIME, config.CLOSING_TIME)
        # Whole-hour starts with at least an hour free, spread across the day.
        starts = [
            m for a, b in self._free_ranges(rid, day)
            for m in range(_minutes(a), _minutes(b) - _DEFAULT_MINUTES + 1, 60)
            if lo <= _hhmm(m) < hi
        ]
        if len(starts) > 4:
            step = (len(starts) - 1) / 3
            starts = [starts[round(i * step)] for i in range(4)]
        return [_nice_time(_hhmm(m)) for m in starts]

    def _pick_option(self, p: nlu.Parsed) -> dict | None:
        opts = self.state["options"]
        n = p.ordinal
        m = re.search(r"\boption (\d)\b|^(\d)$", p.clean.strip())
        if m:
            n = int(m.group(1) or m.group(2))
        if n == -1:
            n = len(opts)
        if n and 1 <= n <= len(opts):
            return opts[n - 1]
        return None

    def _after_pick(self, option: dict) -> Reply:
        st = self.state
        st["options"] = []
        if st["mode"] == "cancel":
            st["slots"]["booking_id"] = option["booking_id"]
            return self._confirm_cancel([option["booking_id"]])
        s = st["slots"]
        s.update({"resource_id": option["resource_id"], "start": option["start"],
                  "end": option["end"], "candidates": [option["resource_id"]]})
        s.pop("auto_end", None)
        st["await"] = None
        return self._continue_booking(nlu.parse("", self.today), skip_merge=True)

    # --------------------------------------------------------- cancel

    def _handle_cancel(self, p: nlu.Parsed) -> Reply:
        st = self.state
        st["mode"] = "cancel"
        active = [b for b in self._my_bookings(BookingFilters(status="Booked")) if self._is_upcoming(b)]
        chosen: list[Booking] = []
        by_id = {b.booking_id: b for b in active}
        if p.codes:
            chosen = [b for b in active if b.booking_code in p.codes]
            if not chosen:
                st.update(new_state())
                return Reply(f"I couldn't find an upcoming booking of yours with code "
                             f"{', '.join(p.codes)}.", ["Show my upcoming bookings"])
        elif p.booking_ids:
            chosen = [by_id[i] for i in p.booking_ids if i in by_id]
        elif (p.ordinal is None and len(st["last_list"]) == 1
              and re.search(r"\b(it|that|this)( one| booking)?\b", p.clean)
              and not (p.dates or p.codes)):
            chosen = [by_id[i] for i in st["last_list"] if i in by_id]
        elif p.ordinal and st["last_list"]:
            idx = p.ordinal - 1 if p.ordinal > 0 else len(st["last_list"]) - 1
            if 0 <= idx < len(st["last_list"]) and st["last_list"][idx] in by_id:
                chosen = [by_id[st["last_list"][idx]]]
        if not chosen:
            pool = active
            if p.date_range:
                a, b = p.date_range
                pool = [x for x in pool if a.isoformat() <= x.booking_date <= b.isoformat()]
            elif p.dates:
                pool = [x for x in pool if x.booking_date == p.dates[0].isoformat()]
            matched, _ = nlu.match_resources(p.clean, self._all_resources())
            if matched:
                ids = {r.resource_id for r in matched}
                pool = [x for x in pool if x.resource_id in ids]
            if p.time.start:
                pool = [x for x in pool if x.start_time <= p.time.start < x.end_time] or pool
            narrowed = len(pool) < len(active)
            if not pool:
                st.update(new_state())
                return Reply("I couldn't find a matching upcoming booking to cancel.",
                             ["Show my upcoming bookings"])
            if len(pool) == 1 or (p.everything and narrowed):
                chosen = pool
            elif p.everything and not narrowed:
                chosen = pool
            else:
                pool.sort(key=lambda b: (b.booking_date, b.start_time))
                pool = pool[:10]
                st["options"] = [{"booking_id": b.booking_id} for b in pool]
                st["last_list"] = [b.booking_id for b in pool]
                st["await"] = "pick"
                return Reply("Which booking should I cancel?\n\n" + self._table(pool)
                             + "\n\nReply with the number or the booking code.",
                             [f"Number {i}" for i in range(1, min(len(pool), 4) + 1)])
        return self._confirm_cancel([b.booking_id for b in chosen])

    def _confirm_cancel(self, ids: list[int]) -> Reply:
        st = self.state
        st["mode"] = "cancel"
        st["slots"]["cancel_ids"] = ids
        st["await"] = "confirm"
        bookings = [self.api.get_booking(self.user, i) for i in ids]
        bookings = [b for b in bookings if b]
        word = "this booking" if len(bookings) == 1 else f"these {len(bookings)} bookings"
        return Reply(f"Cancel {word}?\n\n{self._table(bookings)}", ["Yes, cancel it", "No, keep it"])

    # ------------------------------------------------------- confirm

    def _do_confirmed(self) -> Reply:
        st = self.state
        mode, s = st["mode"], st["slots"]
        last = st["last_list"]
        try:
            if mode == "book":
                booking = self.api.create_booking(
                    self.user,
                    BookingInput(
                        resource_id=s["resource_id"],
                        booking_date=date.fromisoformat(s["date"]),
                        start_time=s["start"],
                        end_time=s["end"],
                        reason=s["reason"],
                    ),
                )
                st.update(new_state())
                st["last_list"] = [booking.booking_id]
                return Reply(
                    f"Booked! **{booking.resource_name}**, "
                    f"{_nice_date(booking.booking_date, self.today)}, "
                    f"{_nice_time(booking.start_time)}-{_nice_time(booking.end_time)}.\n\n"
                    f"Your booking code is **`{booking.booking_code}`**.",
                    ["Show my upcoming bookings", "Cancel it"],
                    changed=True,
                )
            if mode == "cancel":
                done = [self.api.cancel_booking(self.user, i) for i in s["cancel_ids"]]
                st.update(new_state())
                st["last_list"] = last
                names = "; ".join(
                    f"{b.resource_name} {_nice_date(b.booking_date, self.today)} "
                    f"{_nice_time(b.start_time)} (`{b.booking_code}`)" for b in done)
                return Reply(f"Cancelled: {names}.", ["Show my upcoming bookings"], changed=True)
        except (ValidationError, BookingError, PermissionDenied) as error:
            st["await"] = None
            if mode == "book":
                st["slots"].pop("start", None)
                st["slots"].pop("end", None)
            return Reply(_error_text(error) + "\n\nWant to try something else?",
                         self._starter_chips())
        st.update(new_state())
        return self._fallback()
