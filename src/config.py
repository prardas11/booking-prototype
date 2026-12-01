import os
import re
from pathlib import Path

OPENING_TIME = "08:00"
CLOSING_TIME = "20:00"
UNDERUSED_THRESHOLD = 0.20

SLOT_MINUTES = 30
MIN_BOOKING_MINUTES = 30
MAX_BOOKING_MINUTES = 240
MAX_ADVANCE_MONTHS = 6
REASON_MAX_LENGTH = 200

# Groups with fewer bookings than this are shown as "suppressed" (BR-30).
SUPPRESSION_THRESHOLD = 5
SUPPRESSED_LABEL = "suppressed"
# A week is a pressure week when active bookings exceed this multiple of the median (FR-21).
PRESSURE_WEEK_MULTIPLIER = 1.5
# Retention (BR-40 to BR-44): a booking is reviewed this many months after its date, and a
# notice with no reply after this many days defaults to deletion.
RETENTION_MONTHS = 12
RETENTION_REPLY_DAYS = 30
# Default analytics window in calendar days.
DEFAULT_ANALYTICS_DAYS = 30

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.environ.get("BOOKING_DB_PATH", PROJECT_ROOT / "data" / "bookings.db"))
WARWICK_DATASET_PATH = Path(
    os.environ.get("WARWICK_DATASET_PATH", PROJECT_ROOT / "data" / "warwick_people.csv")
)
WARWICK_STUDENT_ID_PATTERN = re.compile(r"^[0-9]{7}$")
WARWICK_USER_ID_PATTERN = re.compile(r"^[0-9]{7}$")
WARWICK_DEPARTMENT_CODES = {
    "APSC": "Applied Sciences",
    "ARTS": "Arts and Humanities",
    "BUSM": "Business and Management",
    "ENGR": "Engineering",
    "HLSC": "Health and Life Sciences",
    "SOCS": "Social Sciences",
}
WARWICK_COURSE_CODES = {
    "APSC01": ("Applied Science", "Applied Sciences"),
    "APSC02": ("Environmental Studies", "Applied Sciences"),
    "ARTS01": ("Creative Practice", "Arts and Humanities"),
    "ARTS02": ("History and Culture", "Arts and Humanities"),
    "BUSM01": ("Business Studies", "Business and Management"),
    "ENGR01": ("Engineering Design", "Engineering"),
    "HLSC01": ("Health Sciences", "Health and Life Sciences"),
    "SOCS01": ("Social Policy", "Social Sciences"),
}
PASSWORD_MIN_LENGTH = 12
LOGIN_FAILURE_LIMIT = 5
LOGIN_LOCKOUT_MINUTES = 5
