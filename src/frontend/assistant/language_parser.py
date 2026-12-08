"""Offline English understanding for the booking assistant (``LanguageParser``).

No network and no model download: intent scoring with typo tolerance, plus entity
extraction for dates, times, durations, resources, booking codes and reasons.
Every function is pure, so it can be tested without Streamlit or a database.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_WEEKDAY_ABBR = {d[:3]: i for i, d in enumerate(WEEKDAYS)} | {"tues": 1, "thur": 3, "thurs": 3}
MONTHS = [
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
]
_MONTH_ABBR = {m[:3]: i + 1 for i, m in enumerate(MONTHS)} | {"sept": 9}
_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "a": 1, "an": 1,
}
_ORDINALS = {
    "first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4,
    "4th": 4, "fifth": 5, "5th": 5, "last": -1,
}

# Words the intent scorer cares about; typos are corrected towards these.
_VOCAB = {
    "book", "booking", "bookings", "reserve", "reservation", "cancel", "cancellation",
    "delete", "remove", "show", "list", "view", "see", "upcoming", "schedule", "available",
    "availability", "free", "room", "study", "computer", "lab", "group", "space",
    "equipment", "specialist", "session", "tomorrow", "today", "yesterday", "help",
    "thanks", "please", "monday", "tuesday", "wednesday", "thursday", "friday",
    "saturday", "sunday", "morning", "afternoon", "evening", "next", "week", "hour",
    "hours", "minutes", "cancelled", "past", "previous", "my", "when",
}

_INTENT_KEYWORDS: dict[str, dict[str, float]] = {
    "book": {
        "book": 3, "reserve": 3, "reservation": 2, "grab": 2, "need": 1.5, "want": 1,
        "get": 1, "make": 1, "hold": 1.5, "secure": 2, "schedule": 1,
    },
    "cancel": {
        "cancel": 4, "cancellation": 4, "delete": 3, "remove": 3, "drop": 2.5,
        "scrap": 2.5, "unbook": 4, "release": 2, "free up": 2.5, "don't need": 3,
        "no longer need": 3.5, "call off": 3,
    },
    "list": {
        "show": 2, "list": 3, "view": 2, "see": 1.5, "what": 1, "which": 1,
        "upcoming": 2.5, "my bookings": 3.5, "my reservations": 3.5, "have i": 2,
        "do i have": 3, "what's booked": 3, "booked in": 1.5, "history": 2.5,
        "check": 1, "find": 1.5, "past": 1, "previous": 1, "cancelled": 1,
    },
    "availability": {
        "available": 3, "availability": 3, "free": 2.5, "open": 1.5, "vacant": 3,
        "when can": 2.5, "is there": 1.5, "slots": 2.5, "slot": 2, "spare": 2,
    },
    "help": {"help": 4, "how do": 2, "what can you": 4, "commands": 3, "options": 2},
    "greet": {"hello": 3, "hi": 3, "hey": 3, "good morning": 3, "good afternoon": 3},
    "thanks": {"thanks": 4, "thank you": 4, "cheers": 3, "ta": 2},
}

_YES = {
    "yes", "y", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm", "confirmed",
    "go ahead", "do it", "please do", "correct", "that's right", "sounds good",
    "absolutely", "book it", "cancel it", "yes please", "affirmative", "perfect",
}
_NO = {
    "no", "n", "nope", "nah", "stop", "don't", "do not", "abort", "never mind",
    "nevermind", "forget it", "not now", "wrong", "no thanks",
}


@dataclass
class TimeRange:
    start: str | None = None  # "HH:MM"
    end: str | None = None
    duration: int | None = None  # minutes


@dataclass
class Parsed:
    text: str
    clean: str
    intent: str | None
    scores: dict[str, float]
    dates: list[date] = field(default_factory=list)
    date_range: tuple[date, date] | None = None
    time: TimeRange = field(default_factory=TimeRange)
    part_of_day: str | None = None
    codes: list[str] = field(default_factory=list)
    booking_ids: list[int] = field(default_factory=list)
    ordinal: int | None = None
    reason: str | None = None
    status: str | None = None
    yes: bool = False
    no: bool = False
    everything: bool = False


# --------------------------------------------------------------- helpers


def _fix_typos(text: str) -> str:
    """Correct misspelt words towards the assistant's vocabulary (e.g. 'tomorow', 'canel')."""
    words = re.findall(r"[a-z']+|[^a-z']+", text)
    out = []
    for word in words:
        if word.isalpha() and len(word) >= 4 and word not in _VOCAB:
            match = difflib.get_close_matches(word, _VOCAB, n=1, cutoff=0.8)
            if match and word not in MONTHS and word[:3] not in _MONTH_ABBR:
                word = match[0]
        out.append(word)
    return "".join(out)


def normalise(text: str) -> str:
    text = text.lower().strip()
    text = text.replace("–", "-").replace("—", "-").replace("’", "'")
    text = re.sub(r"\btmrw?\b|\btmr\b|\b2moro\b|\btomoz\b", "tomorrow", text)
    text = re.sub(r"\btdy\b", "today", text)
    text = re.sub(r"\bpls\b|\bplz\b", "please", text)
    text = re.sub(r"\bhrs?\b", "hours", text)
    text = re.sub(r"\bmins?\b", "minutes", text)
    text = re.sub(r"\s+", " ", text)
    return _fix_typos(text)


def _contains(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z]){re.escape(phrase)}(?![a-z])", text) is not None


def score_intents(text: str) -> dict[str, float]:
    scores = {
        intent: sum(w for phrase, w in words.items() if _contains(text, phrase))
        for intent, words in _INTENT_KEYWORDS.items()
    }
    # "booking(s)" as a noun points at listing; as a verb it is "book".
    if re.search(r"\b(my|the|our|all|any)\s+(\w+\s+)?bookings?\b", text):
        scores["list"] += 1.5
    if _contains(text, "cancelled") and not re.search(r"\bcancel\b", text):
        scores["cancel"] -= 4
        scores["list"] += 1
    if scores["cancel"] > 0:
        scores["book"] -= 1  # "cancel my booking" is not a new booking
    if re.search(r"\b(is|are)\b.*\b(free|available)\b|\bfree\b.*\?", text):
        scores["availability"] += 1.5
    return scores


def detect_intent(text: str) -> tuple[str | None, dict[str, float]]:
    scores = score_intents(text)
    best = max(scores, key=scores.get)
    return (best if scores[best] >= 1.5 else None), scores


# ------------------------------------------------------------------ dates


def _next_weekday(today: date, weekday: int, *, force_next_week: bool = False) -> date:
    days = (weekday - today.weekday()) % 7
    if force_next_week:
        # "next friday": the Friday of next week.
        monday_next = today + timedelta(days=7 - today.weekday())
        return monday_next + timedelta(days=weekday)
    return today + timedelta(days=days)


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _future(today: date, month: int, day: int, year: int | None) -> date | None:
    if year is not None:
        if year < 100:
            year += 2000
        return _safe_date(year, month, day)
    found = _safe_date(today.year, month, day)
    if found and found < today - timedelta(days=60):
        found = _safe_date(today.year + 1, month, day)
    return found


def parse_dates(text: str, today: date) -> tuple[list[date], tuple[date, date] | None]:
    found: list[tuple[int, date]] = []
    span: tuple[date, date] | None = None

    def add(pos: int, value: date | None) -> None:
        if value is not None:
            found.append((pos, value))

    for m in re.finditer(r"\bday after tomorrow\b", text):
        add(m.start(), today + timedelta(days=2))
    cleaned = re.sub(r"\bday after tomorrow\b", " ", text)
    for m in re.finditer(r"\btoday\b|\btonight\b|\bthis (morning|afternoon|evening)\b", cleaned):
        add(m.start(), today)
    for m in re.finditer(r"\btomorrow\b", cleaned):
        add(m.start(), today + timedelta(days=1))
    for m in re.finditer(r"\byesterday\b", cleaned):
        add(m.start(), today - timedelta(days=1))
    for m in re.finditer(r"\bin (\d+|[a-z]+) (day|days|week|weeks)\b", cleaned):
        n = int(m.group(1)) if m.group(1).isdigit() else _NUMBER_WORDS.get(m.group(1))
        if n:
            add(m.start(), today + timedelta(days=n * (7 if "week" in m.group(2) else 1)))

    weekday_names = "|".join(WEEKDAYS + sorted(_WEEKDAY_ABBR, key=len, reverse=True))
    for m in re.finditer(rf"\b(next|this|coming|on)?\s*({weekday_names})\b", cleaned):
        name = m.group(2)
        idx = WEEKDAYS.index(name) if name in WEEKDAYS else _WEEKDAY_ABBR[name]
        add(m.start(2), _next_weekday(today, idx, force_next_week=m.group(1) == "next"))

    month_names = "|".join(MONTHS + sorted(_MONTH_ABBR, key=len, reverse=True))

    def month_no(name: str) -> int:
        return MONTHS.index(name) + 1 if name in MONTHS else _MONTH_ABBR[name]

    # 12 dec / 12th of december 2026
    for m in re.finditer(
        rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({month_names})\b(?:,? (\d{{4}}))?", cleaned
    ):
        add(m.start(), _future(today, month_no(m.group(2)), int(m.group(1)),
                               int(m.group(3)) if m.group(3) else None))
    # december 12 / dec 12th, 2026
    for m in re.finditer(
        rf"\b({month_names}) (\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? (\d{{4}}))?", cleaned
    ):
        add(m.start(), _future(today, month_no(m.group(1)), int(m.group(2)),
                               int(m.group(3)) if m.group(3) else None))
    # 2026-12-12
    for m in re.finditer(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", cleaned):
        add(m.start(), _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
    # 12/12 or 12/12/2026 (UK day/month order)
    for m in re.finditer(r"(?<![\d:])(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?(?![\d:])", cleaned):
        add(m.start(), _future(today, int(m.group(2)), int(m.group(1)),
                               int(m.group(3)) if m.group(3) else None))
    # "the 15th"
    for m in re.finditer(r"\b(?:the|on) (\d{1,2})(?:st|nd|rd|th)\b(?! of)(?! [a-z]+ \d)", cleaned):
        day_no = int(m.group(1))
        candidate = _safe_date(today.year, today.month, day_no)
        if candidate and candidate < today:
            nm = today.month % 12 + 1
            candidate = _safe_date(today.year + (today.month == 12), nm, day_no)
        add(m.start(), candidate)

    if re.search(r"\bnext week\b", cleaned):
        start = today + timedelta(days=7 - today.weekday())
        span = (start, start + timedelta(days=6))
    elif re.search(r"\bthis week\b", cleaned):
        span = (today, today + timedelta(days=6 - today.weekday()))
    elif re.search(r"\bthis weekend\b|\bweekend\b", cleaned):
        sat = _next_weekday(today, 5)
        span = (sat, sat + timedelta(days=1))
    elif re.search(r"\bnext month\b", cleaned):
        first = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
        nxt = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
        span = (first, nxt - timedelta(days=1))
    elif re.search(r"\bthis month\b", cleaned):
        nxt = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
        span = (today, nxt - timedelta(days=1))

    found.sort(key=lambda item: item[0])
    unique: list[date] = []
    for _, value in found:
        if value not in unique:
            unique.append(value)
    return unique, span


# ------------------------------------------------------------------ times

_TIME_TOKEN = r"(noon|midday|midnight|\d{1,2}(?::\d{2}|\.\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?|\d{4}h?)"


def _to_minutes(token: str, *, meridiem_hint: str | None = None) -> int | None:
    token = token.strip().replace(".", ":").replace("a:m:", "am").replace("p:m:", "pm")
    if token in ("noon", "midday"):
        return 12 * 60
    if token == "midnight":
        return 0
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", token)
    if not m:
        m4 = re.fullmatch(r"(\d{2})(\d{2})h?", token)
        if not m4:
            return None
        hour, minute, mer = int(m4.group(1)), int(m4.group(2)), None
    else:
        hour, minute, mer = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    mer = mer or meridiem_hint
    if hour > 23 or minute > 59:
        return None
    if mer == "pm" and hour < 12:
        hour += 12
    elif mer == "am" and hour == 12:
        hour = 0
    elif mer is None and 1 <= hour <= 7:
        hour += 12  # the building is open 08:00-20:00, so "at 3" means 15:00
    return hour * 60 + minute


def _fmt(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _round_slot(minutes: int, slot: int = 30) -> int:
    return -(-minutes // slot) * slot


def parse_duration(text: str) -> int | None:
    m = re.search(r"\b(?:for )?(\d+(?:\.\d+)?|[a-z]+) and a half hours?\b", text)
    if m:
        n = float(m.group(1)) if m.group(1)[0].isdigit() else _NUMBER_WORDS.get(m.group(1))
        if n:
            return int(n * 60 + 30)
    if re.search(r"\b(half an hour|half hour|30 minutes)\b", text):
        return 30
    if re.search(r"\b(an hour and a half|hour and a half)\b", text):
        return 90
    m = re.search(r"\b(\d+(?:\.\d+)?|[a-z]+) ?(hours?|h)\b", text)
    if m:
        n = float(m.group(1)) if m.group(1)[0].isdigit() else _NUMBER_WORDS.get(m.group(1))
        if n:
            return int(n * 60)
    m = re.search(r"\b(\d+) ?minutes\b", text)
    if m:
        return int(m.group(1))
    return None


def parse_times(text: str) -> tuple[TimeRange, str | None]:
    tr = TimeRange()
    work = re.sub(r"\b\d{4}-\d{1,2}-\d{1,2}\b", " ", text)
    work = re.sub(r"(?<![\d:])\d{1,2}/\d{1,2}(?:/\d{2,4})?(?![\d:])", " ", work)
    work = re.sub(r"\b\d{6}\b", " ", work)  # booking codes are not times
    # Ranges: 2-4pm, 2pm-4pm, from 10 to 12, between 1 and 3pm, 10am until noon
    rng = re.search(
        rf"(?:from |between )?{_TIME_TOKEN}\s*(?:-|to|till|until|and|through)\s*{_TIME_TOKEN}",
        work,
    )
    if rng and re.search(r"(from|between|-|am|pm|:|noon|midday)", rng.group(0)):
        end_token = rng.group(2).strip()
        mer_end = re.search(r"(am|pm)", end_token)
        hint = mer_end.group(1) if mer_end and not re.search(r"(am|pm)", rng.group(1)) else None
        start = _to_minutes(rng.group(1), meridiem_hint=hint)
        end = _to_minutes(end_token)
        if start is not None and end is not None:
            if hint == "pm" and start > end:  # "11-1pm" -> 11:00-13:00
                start -= 12 * 60
            tr.start, tr.end = _fmt(start), _fmt(end)
    if tr.start is None:
        # Only accept bare numbers when they clearly read as times.
        for m in re.finditer(
            rf"(\bat |\bfrom |\bstarting (?:at )?|@ ?|\baround |\bafter )?{_TIME_TOKEN}(?=\s|$|[,.?!])",
            work,
        ):
            token = m.group(2)
            prefixed = bool(m.group(1))
            explicit = bool(re.search(r"am|pm|:|noon|midday|midnight", token))
            if not (prefixed or explicit):
                continue
            # skip "for 2 hours" / "in 3 days" / dates like "12 dec"
            tail = work[m.end(): m.end() + 10]
            if re.match(r"\s*(hours?|minutes|days?|weeks?|people|seats|st|nd|rd|th)\b", tail):
                continue
            if re.match(rf"\s*(of )?({'|'.join(MONTHS)}|{'|'.join(_MONTH_ABBR)})\b", tail):
                continue
            value = _to_minutes(token)
            if value is not None:
                tr.start = _fmt(value)
                break
    part = None
    for name in ("morning", "afternoon", "evening", "lunchtime", "lunch"):
        if _contains(text, name):
            part = "afternoon" if name.startswith("lunch") else name
            break
    tr.duration = parse_duration(work)
    if tr.start and not tr.end and tr.duration:
        tr.end = _fmt(_to_minutes(tr.start) + tr.duration)
    return tr, part


# --------------------------------------------------------------- the rest


def parse_reason(original: str) -> str | None:
    text = original.strip()
    patterns = [
        r"\b(?:reason|purpose)\s*(?:is|:|-)\s*(.+)$",
        r"\b(?:because|cause|since)\s+(.+)$",
        r"\bso (?:that )?(?:i|we) can\s+(.+)$",
        r"\bto (study|revise|work on|prepare|practise|practice|meet|finish|do|write|"
        r"discuss|review|run|hold|have|catch up|rehearse|record|test|print|use)\b(.*)$",
        r"\bfor (?:a |an |my |our |the )?((?:group |team |project |dissertation |exam |"
        r"study |revision |coursework |lab |tutorial |team )*(?:meeting|revision|study|"
        r"project|coursework|dissertation|assignment|presentation|exam prep|interview|"
        r"tutorial|practice|rehearsal|seminar|lab work|research|group work|teamwork|"
        r"revision session|study session|work))\b(.*)$",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            reason = re.sub(r"\s+", " ", " ".join(g for g in m.groups() if g)).strip(" .,!?")
            # Trim trailing date/time chatter: "to revise tomorrow at 3pm"
            reason = re.split(
                r"\b(?:tomorrow|today|tonight|on (?:mon|tue|wed|thu|fri|sat|sun)|next |"
                r"at \d|from \d|between \d|\d{1,2}(?::\d{2})?\s*(?:am|pm)|in (?:study|computer|"
                r"group|specialist|academic))",
                reason, maxsplit=1, flags=re.IGNORECASE,
            )[0].strip(" .,!?")
            if len(reason) >= 3:
                return reason[0].upper() + reason[1:]
    return None


def parse_status(text: str) -> str | None:
    if re.search(r"\bcancelled\b|\bcanceled\b", text):
        return "Cancelled"
    if re.search(r"\b(past|previous|history|old|attended|earlier)\b", text):
        return "past"
    if re.search(r"\b(all|every|everything)\b", text):
        return "all"
    return None


def is_yes(text: str) -> bool:
    t = text.strip(" .!?").lower()
    return t in _YES or any(t.startswith(p + " ") for p in _YES if len(p) > 2) or t.startswith("yes")


def is_no(text: str) -> bool:
    t = text.strip(" .!?").lower()
    return t in _NO or t.startswith(("no ", "no,", "nope", "don't", "do not", "cancel that"))


def parse(text: str, today: date) -> Parsed:
    clean = normalise(text)
    intent, scores = detect_intent(clean)
    dates, span = parse_dates(clean, today)
    time_range, part = parse_times(clean)
    codes = re.findall(r"(?<!\d)(\d{6})(?!\d)", clean)
    ids = [int(x) for x in re.findall(r"(?:#|\bbooking (?:id |number |no\.? )?)(\d{1,5})\b", clean)]
    ordinal = None
    for word, n in _ORDINALS.items():
        if re.search(rf"\b(the )?{re.escape(word)}( one| booking)?\b", clean) and not re.search(
            rf"\b{re.escape(word)} (of )?({'|'.join(MONTHS)}|{'|'.join(_MONTH_ABBR)})\b", clean
        ):
            if word == "last" and re.search(r"\blast (week|month|year)\b", clean):
                continue
            ordinal = n
            break
    m = re.search(r"\b(?:number|no\.?|option) (\d{1,2})\b|^(\d{1,2})$", clean.strip())
    if m and ordinal is None:
        ordinal = int(m.group(1) or m.group(2))
    return Parsed(
        text=text,
        clean=clean,
        intent=intent,
        scores=scores,
        dates=dates,
        date_range=span,
        time=time_range,
        part_of_day=part,
        codes=codes,
        booking_ids=ids,
        ordinal=ordinal,
        reason=parse_reason(text),
        status=parse_status(clean),
        yes=is_yes(clean),
        no=is_no(clean),
        everything=bool(re.search(r"\b(all|every|everything)\b", clean)),
    )


# ----------------------------------------------------------- resources


@dataclass(frozen=True)
class ResourceRef:
    resource_id: int
    name: str
    resource_type: str
    department: str | None


_TYPE_SYNONYMS = {
    "Study Room": ["study room", "study space", "quiet room", "room", "study"],
    "Computer Lab": ["computer lab", "computer room", "pc lab", "it lab", "lab", "computers",
                     "computer"],
    "Group-work Space": ["group work space", "group-work space", "group space", "group room",
                         "team room", "groupwork", "group work", "meeting room", "group"],
    "Specialist Equipment": ["specialist equipment", "equipment", "specialist", "kit",
                             "3d printer", "printer", "microscope"],
    "Academic Support Session": ["academic support session", "academic support",
                                 "support session", "tutoring", "tutor", "session"],
}


def match_resources(text: str, resources: list[ResourceRef]) -> tuple[list[ResourceRef], str | None]:
    """Resources the text names: an exact one ("study room 2"), else all of a type."""
    clean = normalise(text).replace("-", " ")
    clean = re.sub(r"\bno\.? ?(\d)", r"\1", clean)
    word_numbers = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5"}
    for word, digit in word_numbers.items():
        clean = re.sub(rf"\b(room|lab|space|equipment|session) {word}\b", rf"\1 {digit}", clean)
    # Exact names, allowing small typos: "studdy room 2", "comp lab 1", "lab 3".
    exact = []
    for r in resources:
        name = r.name.lower().replace("-", " ")
        if name in clean:
            exact.append(r)
    if not exact:
        number = re.search(r"\b(room|lab|space|equipment|session|support) ?(\d{1,2})\b", clean)
        if number:
            n = number.group(2)
            rtype = _type_in(clean)
            candidates = [r for r in resources if r.name.endswith(f" {n}")]
            if rtype:
                candidates = [r for r in candidates if r.resource_type == rtype]
            else:
                noun = number.group(1)
                candidates = [
                    r for r in candidates
                    if noun in r.name.lower() or (noun == "room" and r.resource_type == "Study Room")
                ]
            if len(candidates) == 1:
                exact = candidates
    if exact:
        return exact, exact[0].resource_type
    rtype = _type_in(clean)
    if rtype:
        dept = _department_in(clean, resources)
        pool = [r for r in resources if r.resource_type == rtype]
        if dept:
            pool = [r for r in pool if r.department == dept] or pool
        return pool, rtype
    return [], None


def _type_in(clean: str) -> str | None:
    best, best_len = None, 0
    for rtype, words in _TYPE_SYNONYMS.items():
        for w in words:
            if _contains(clean, w) and len(w) > best_len:
                best, best_len = rtype, len(w)
    if best is None:
        tokens = re.findall(r"[a-z]+", clean)
        for rtype, words in _TYPE_SYNONYMS.items():
            for w in words:
                if " " in w:
                    continue
                if difflib.get_close_matches(w, tokens, n=1, cutoff=0.85) and len(w) > best_len:
                    best, best_len = rtype, len(w)
    return best


def _department_in(clean: str, resources: list[ResourceRef]) -> str | None:
    depts = {r.department for r in resources if r.department}
    for d in depts:
        key = d.lower()
        first = key.split()[0]
        if key in clean or (len(first) > 4 and _contains(clean, first)):
            return d
    return None


class LanguageParser:
    """Entry points used by the assistant; the helpers above stay pure functions."""

    parse = staticmethod(parse)
    match_resources = staticmethod(match_resources)
    is_yes = staticmethod(is_yes)
    is_no = staticmethod(is_no)
