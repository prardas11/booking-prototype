import os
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
# Default analytics window in calendar days.
DEFAULT_ANALYTICS_DAYS = 30

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(
    os.environ.get("BOOKING_DB_PATH", PROJECT_ROOT / "data" / "bookings.db")
)
