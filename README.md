# Learning-Resource Booking Prototype

A small Python 3.11+ Streamlit web prototype using SQLite, pandas, matplotlib and pytest.

## Set up (macOS / Linux)

```text
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

## Set up (Windows, PowerShell)

```text
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

## Run the app

```text
streamlit run src/booking_app/app.py
```

On first launch the application seeds synthetic departments, courses, resources and users (Student, Staff and Manager accounts). Log in by selecting a seeded user in the sidebar. This is a simulated login, and the seeded data contains no real student or staff identifiers.

## Rules set in config

- Opening hours: 08:00 to 20:00, in 30-minute slots.
- Booking statuses: Booked, Cancelled, Attended, No-show.
- Booked, Attended and No-show are active and block a slot. Cancelled does not.
- Underused threshold: 20% utilisation.

These values are set in `src/booking_app/config.py`.

## Run the tests

```text
python -m pytest
```

Tests use an in-memory SQLite database. The application database is `booking.sqlite3` in the project folder, and Git ignores it.