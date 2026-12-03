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

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# ------------------------------------------------------------ sign-in (v7)
# Public URL of the Streamlit app, used to build one-time sign-in links in emails.
APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://localhost:8501").rstrip("/")
# Email codes and links.
EMAIL_CODE_LENGTH = 6
EMAIL_CODE_TTL_MINUTES = 10
EMAIL_CODE_MAX_ATTEMPTS = 5
EMAIL_CODE_RESEND_SECONDS = 60
# Server-side secret mixed into code/token hashes. When unset, a random per-process
# value is used, so pending codes stop working after a restart (fine for development).
AUTH_OTP_PEPPER = os.environ.get("AUTH_OTP_PEPPER", "")
# Mock directory: sign-in with an email that is not in warwick_people creates an active
# directory record (role from the mock role check below) and an account.
# Set AUTH_AUTO_ENROL=0 to require a directory entry.
AUTH_AUTO_ENROL = os.environ.get("AUTH_AUTO_ENROL", "1").strip().casefold() not in {
    "0",
    "false",
    "no",
    "off",
}
AUTO_ENROL_DEPARTMENT_CODE = "ENGR"
AUTO_ENROL_COURSE_CODE = "ENGR01"
# New directory IDs per role (same ranges as the synthetic directory fixture).
AUTO_ENROL_ID_RANGES = {
    "Student": (1_000_000, 1_999_999),
    "Staff": (2_000_000, 2_999_999),
    "Manager": (3_000_000, 3_999_999),
}


def _email_list(name: str) -> frozenset[str]:
    return frozenset(
        item.strip().lower() for item in os.environ.get(name, "").split(",") if item.strip()
    )


# Mock directory role check for people who are not in warwick_people yet.
# 1. Emails listed here get that role.
MOCK_MANAGER_EMAILS = _email_list("MOCK_MANAGER_EMAILS")
MOCK_STAFF_EMAILS = _email_list("MOCK_STAFF_EMAILS")
# 2. Otherwise the start of the email name decides (manager.x@..., staff.x@...).
MOCK_MANAGER_PREFIXES = ("manager", "mgr")
MOCK_STAFF_PREFIXES = ("staff",)
# 3. Everyone else is a Student.
# OIDC issuers recognised by the app (Streamlit native st.login providers).
OIDC_PROVIDERS = {
    "google": ("https://accounts.google.com", "accounts.google.com"),
    "microsoft": ("https://login.microsoftonline.com/",),
}
OIDC_PROVIDER_LABELS = {"google": "Google", "microsoft": "Microsoft"}
# Registration (mock registry): the first digit of a new 7-digit ID gives the role.
REGISTRY_ROLE_BY_ID_PREFIX = {"1": "Student", "2": "Staff", "3": "Manager"}
# Mock login: the demo-account panel and "sign in with a registry ID" (no password).
# Set MOCK_LOGIN_ENABLED=0 to turn both off.
MOCK_LOGIN_ENABLED = os.environ.get("MOCK_LOGIN_ENABLED", "1").strip().casefold() not in {
    "0",
    "false",
    "no",
    "off",
}
# Stored instead of a password hash for accounts created by mock login by ID.
MOCK_LOGIN_PASSWORD_MARKER = "!mock"
# Stored instead of a password hash for accounts created by OIDC sign-in.
# It never verifies, because it is not a valid scrypt record.
OIDC_ONLY_PASSWORD_MARKER = "!oidc"
# Outgoing email. When SMTP_HOST is unset, emails are written to the app log instead.
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USERNAME = os.environ.get("SMTP_USERNAME", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
SMTP_FROM = os.environ.get("SMTP_FROM", "no-reply@booking.localhost")
