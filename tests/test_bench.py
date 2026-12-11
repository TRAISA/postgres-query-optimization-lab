"""Smoke test of the benchmark harness on the tiny test database."""

from __future__ import annotations

import pytest

from query_lab import bench
from query_lab.cases import CASES_BY_ID

pytestmark = pytest.mark.db


@pytest.fixture
def quick(monkeypatch, tmp_path):
    """Few runs, and plans written to a temporary folder instead of results/."""
    for name, value in [("MAX_RUNS", 2), ("MIN_RUNS", 2), ("WRITE_RUNS", 1)]:
        monkeypatch.setattr(bench, name, value)
    monkeypatch.setattr(bench, "PLANS_DIR", tmp_path)
    return tmp_path


def test_run_case_measures_an_index_fix(db, quick):
    case = CASES_BY_ID["02"]
    db.execute(case.sql("teardown"))
    timings, cost = bench.run_case(db, case)
    assert [t.variant for t in timings] == ["before", "after"]
    assert timings[0].rows == timings[1].rows > 0
    assert all(t.runs == 2 and t.median_ms > 0 for t in timings)
    assert cost.extra_storage_bytes > 0 and "ix_fact_orders_customer_history" in cost.new_objects
    assert cost.write_before_ms > 0 and cost.write_after_ms > 0
    assert (quick / "02_before.txt").read_text().startswith("Limit")
    exists = "SELECT TO_REGCLASS('shop.ix_fact_orders_customer_history')"
    assert db.execute(exists).fetchone()[0] is None, "run_case must undo the fix"


def test_partition_migration_is_not_counted_as_extra_storage(db, quick):
    case = CASES_BY_ID["06"]
    db.execute(case.sql("teardown"))
    table = db.execute("SELECT pg_total_relation_size('shop.web_events')").fetchone()[0]
    _, cost = bench.run_case(db, case)
    # The copied table replaces the old one; only the difference (wider key, BRIN) counts.
    assert abs(cost.extra_storage_bytes) < table / 2
    kind = "SELECT relkind FROM pg_class WHERE oid = 'shop.web_events'::regclass"
    assert db.execute(kind).fetchone()[0] == "r", "teardown must restore the plain table"
