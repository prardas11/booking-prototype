"""Benchmark analytics at 3,000 seeded bookings (T4-01, NFR-05).

Run with:  python -m booking_app.benchmark

Times the analytics report in two separate steps:
* retrieval - the SQL reads (bookings, resources, closures, departments, courses);
* analysis  - every pandas table on the analytics page, including suppression.
NFR-05's target is under 2 seconds in total on a laptop.
"""
import argparse
import tempfile
import time
from datetime import date
from pathlib import Path

from booking_app import analytics, config, repositories
from booking_app.db import get_connection
from booking_app.models import DateRange
from booking_app.seed import seed_database

PERIOD = DateRange(date(2025, 9, 1), date(2025, 11, 30))  # the whole seeded semester


def run_benchmark(db_path) -> dict:
    """Seed a fresh database at db_path and time retrieval and analysis."""
    seed_database(db_path, reset=True)
    connection = get_connection(Path(db_path))
    try:
        bookings = connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]

        start = time.perf_counter()
        rows = repositories.fetch_analytics_rows(connection, PERIOD)
        resources = repositories.fetch_resources(connection)
        closures = repositories.fetch_closures(connection, PERIOD)
        departments = repositories.fetch_departments(connection)
        courses = repositories.fetch_courses(connection)
        retrieval_seconds = time.perf_counter() - start

        start = time.perf_counter()
        frame = analytics.bookings_frame(rows)
        analytics.summary(frame)
        analytics.resource_frequency(frame)
        analytics.busiest_days(frame)
        analytics.busiest_hours(frame)
        analytics.day_hour_matrix(frame)
        analytics.cancellation_summary(frame)
        analytics.resource_utilisation(frame, resources, PERIOD, closures, config.UNDERUSED_THRESHOLD)
        analytics.booking_trends(frame, "W")
        analytics.pressure_weeks(frame, PERIOD)
        analytics.privacy_safe_group_summary(frame, "department", departments)
        analytics.privacy_safe_group_summary(frame, "course", [*courses, analytics.NO_COURSE_LABEL])
        analysis_seconds = time.perf_counter() - start
    finally:
        connection.close()

    return {
        "bookings": bookings,
        "retrieval_seconds": retrieval_seconds,
        "analysis_seconds": analysis_seconds,
    }


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Benchmark analytics at 3,000 bookings.")
    parser.add_argument("--db", type=Path, help="database file to create (default: a temporary file)")
    args = parser.parse_args(argv)

    if args.db:
        result = run_benchmark(args.db)
    else:
        with tempfile.TemporaryDirectory() as folder:
            result = run_benchmark(Path(folder) / "benchmark.db")

    total = result["retrieval_seconds"] + result["analysis_seconds"]
    print(f"Benchmark on {result['bookings']} bookings")
    print(f"  Retrieval: {result['retrieval_seconds']:.3f} s")
    print(f"  Analysis:  {result['analysis_seconds']:.3f} s")
    print(f"  Total:     {total:.3f} s (NFR-05 target: under 2 s)")


if __name__ == "__main__":
    main()
