"""T4-01: analytics benchmark at 3,000 seeded bookings (NFR-05).

No timing limit is asserted, so the tests cannot fail on a slow machine.
"""

import pytest
from features.analytics.benchmark import Benchmark


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    return Benchmark.run_benchmark(tmp_path_factory.mktemp("bench") / "bench.db")


def test_benchmark_uses_exactly_3000_seeded_bookings(result):
    assert result["bookings"] == 3000


def test_benchmark_reports_retrieval_and_analysis_time_separately(result):
    assert result["retrieval_seconds"] >= 0
    assert result["analysis_seconds"] >= 0


def test_command_prints_both_times(tmp_path, capsys):
    Benchmark.main(["--db", str(tmp_path / "bench.db")])

    output = capsys.readouterr().out
    assert "3000 bookings" in output
    assert "Retrieval" in output
    assert "Analysis" in output
