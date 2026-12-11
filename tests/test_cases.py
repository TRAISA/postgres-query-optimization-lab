"""Every case's fast query must return exactly the rows of its slow query (tiny scale).

CI runs these; the timings themselves come from `make bench` at full scale.
"""

from __future__ import annotations

import pytest

from query_lab.cases import CASES, Case
from query_lab.config import CASES_DIR

REQUIRED = ("before", "after", "setup", "teardown")


def test_registry_matches_the_sql_folders():
    assert [c.slug for c in CASES] == sorted(p.name for p in CASES_DIR.iterdir() if p.is_dir())
    assert [c.id for c in CASES] == [f"{i:02d}" for i in range(1, len(CASES) + 1)]
    for case in CASES:
        assert case.slug.startswith(case.id + "_")
        for name in REQUIRED:
            assert case.sql(name), f"{case.slug}/{name}.sql is missing"
        assert (case.sql("write") is None) == (case.write_table is None), case.slug
        assert case.problem and case.fix and case.tradeoff and case.expect_after


def objects(db) -> set[tuple[str, str]]:
    rows = db.execute(
        """SELECT c.relname, c.relkind::TEXT FROM pg_class c
           JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'shop'"""
    ).fetchall()
    return set(rows)


@pytest.mark.db
@pytest.mark.parametrize("case", CASES, ids=[c.slug for c in CASES])
def test_after_returns_the_same_rows_as_before(db, case: Case):
    db.execute(case.sql("teardown"))
    baseline = objects(db)
    before = db.execute(case.sql("before")).fetchall()
    db.execute(case.sql("setup"))
    try:
        after = db.execute(case.sql("after")).fetchall()
        if case.sql("maintain"):
            db.execute(case.sql("maintain"))
            assert db.execute(case.sql("after")).fetchall() == after
        if case.sql("write"):  # the write test must work with the fix in place
            with db.transaction(force_rollback=True):
                db.execute(case.sql("write"))
    finally:
        db.execute(case.sql("teardown"))
    assert before, "the slow query returned no rows; the test data is too small"
    assert after == before
    assert objects(db) == baseline, "teardown.sql did not undo setup.sql"


@pytest.mark.db
def test_setup_and_teardown_can_run_twice(db):
    for case in CASES:
        db.execute(case.sql("teardown"))
        db.execute(case.sql("teardown"))
    for case in CASES:
        db.execute(case.sql("setup"))
    for case in CASES:
        db.execute(case.sql("teardown"))
