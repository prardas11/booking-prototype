"""Benchmark analytics at 3,000 seeded bookings (T4-01, NFR-05).

Run with:  python -m booking_app.benchmark

Times two steps separately for every export:
* retrieval - the SQL queries that fetch rows from SQLite;
* analysis  - the allow-list, small-group suppression and CSV steps.
NFR-05's target is under 2 seconds in total on a laptop.
"""
import argparse
import sqlite3
import tempfile
import time
from datetime import date
from pathlib import Path

from booking_app.seed import seed_database
from booking_app.services.analytics_service import QUERIES, rows_to_csv

PERIOD = (date(2025, 9, 1), date(2025, 11, 30))  # the whole seeded semester


def run_benchmark(db_path) -> dict:
    """Seed a fresh database at db_path and time retrieval and analysis."""
    seed_database(db_path, reset=True)
    connection = sqlite3.connect(db_path)
    try:
        bookings = connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]

        start = time.perf_counter()
        rows = {name: query(connection, *PERIOD) for name, query in QUERIES.items()}
        retrieval_seconds = time.perf_counter() - start

        start = time.perf_counter()
        for name, frame in rows.items():
            rows_to_csv(name, frame)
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
