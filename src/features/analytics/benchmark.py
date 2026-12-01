"""Benchmark analytics at 3,000 seeded bookings (T4-01, NFR-05).

Run with:  python -m features.analytics.benchmark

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

import config
from features.analytics.booking_frame import NO_COURSE_LABEL, BookingFrame
from features.analytics.no_show_metrics import NoShowMetrics
from features.analytics.privacy_filter import PrivacyFilter
from features.analytics.usage_metrics import UsageMetrics
from features.analytics.utilisation_metrics import UtilisationMetrics
from models.date_range import DateRange
from models.resource import RESOURCE_TYPES
from repositories.analytics_repository import AnalyticsRepository
from repositories.database import Database
from repositories.department_repository import DepartmentRepository
from repositories.resource_repository import ResourceRepository
from repositories.seeder import Seeder

PERIOD = DateRange(date(2025, 9, 1), date(2025, 11, 30))  # the whole seeded semester


class Benchmark:
    @staticmethod
    def run_benchmark(db_path) -> dict:
        """Seed a fresh database at db_path and time retrieval and analysis."""
        Seeder.seed_database(db_path, reset=True)
        connection = Database(Path(db_path)).connect()
        try:
            bookings = connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]

            start = time.perf_counter()
            rows = AnalyticsRepository(connection).fetch_analytics_rows(PERIOD)
            resources = ResourceRepository(connection).fetch_resources()
            closures = ResourceRepository(connection).fetch_closures(PERIOD)
            departments = DepartmentRepository(connection).fetch_departments()
            courses = DepartmentRepository(connection).fetch_courses()
            retrieval_seconds = time.perf_counter() - start

            start = time.perf_counter()
            frame = BookingFrame.bookings_frame(rows)
            UsageMetrics.summary(frame)
            UsageMetrics.resource_frequency(frame)
            UsageMetrics.busiest_days(frame)
            UsageMetrics.busiest_hours(frame)
            UsageMetrics.day_hour_matrix(frame)
            UsageMetrics.cancellation_summary(frame)
            UtilisationMetrics.resource_utilisation(
                frame, resources, PERIOD, closures, config.UNDERUSED_THRESHOLD
            )
            UsageMetrics.booking_trends(frame, "W")
            UtilisationMetrics.pressure_weeks(frame, PERIOD)
            PrivacyFilter.privacy_safe_group_summary(frame, "department", departments)
            PrivacyFilter.privacy_safe_group_summary(frame, "course", [*courses, NO_COURSE_LABEL])
            today = date.today()
            NoShowMetrics.overall_rate(frame, today)
            NoShowMetrics.rates_by_group(frame, "resource_type", today, list(RESOURCE_TYPES))
            NoShowMetrics.rates_by_group(frame, "department", today, departments)
            NoShowMetrics.rates_by_group(frame, "course", today, [*courses, NO_COURSE_LABEL])
            analysis_seconds = time.perf_counter() - start
        finally:
            connection.close()

        return {
            "bookings": bookings,
            "retrieval_seconds": retrieval_seconds,
            "analysis_seconds": analysis_seconds,
        }

    @staticmethod
    def main(argv=None) -> None:
        parser = argparse.ArgumentParser(description="Benchmark analytics at 3,000 bookings.")
        parser.add_argument(
            "--db", type=Path, help="database file to create (default: a temporary file)"
        )
        args = parser.parse_args(argv)

        if args.db:
            result = Benchmark.run_benchmark(args.db)
        else:
            with tempfile.TemporaryDirectory() as folder:
                result = Benchmark.run_benchmark(Path(folder) / "benchmark.db")

        total = result["retrieval_seconds"] + result["analysis_seconds"]
        print(f"Benchmark on {result['bookings']} bookings")
        print(f"  Retrieval: {result['retrieval_seconds']:.3f} s")
        print(f"  Analysis:  {result['analysis_seconds']:.3f} s")
        print(f"  Total:     {total:.3f} s (NFR-05 target: under 2 s)")


if __name__ == "__main__":
    Benchmark.main()
