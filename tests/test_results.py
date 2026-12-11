"""Checks on the committed benchmark results (no database needed)."""

from __future__ import annotations

import pytest

from query_lab.cases import CASES
from query_lab.config import RESULTS_DIR
from query_lab.docs import START, results_table
from query_lab.results import fmt_bytes, fmt_ms, fmt_x, load


@pytest.fixture(scope="module")
def results():
    return load()


def test_every_case_has_before_and_after_results(results):
    assert list(results["case_id"]) == [c.id for c in CASES]
    assert results[["before_median_ms", "after_median_ms"]].notna().all().all()
    assert (results["before_rows"] == results["after_rows"]).all()


def test_every_fix_is_faster(results):
    assert (results["speedup"] > 2).all(), results[["case_id", "speedup"]]


def test_every_dashboard_query_is_sub_second_after_the_fix(results):
    assert (results["after_p95_ms"] < 1000).all(), results[["case_id", "after_p95_ms"]]


@pytest.mark.parametrize("case", CASES, ids=[c.slug for c in CASES])
def test_plans_show_the_intended_access_path(case):
    after = (RESULTS_DIR / "plans" / f"{case.id}_after.txt").read_text(encoding="utf-8")
    for text in case.expect_after:
        assert text in after, f"case {case.id}: expected {text!r} in the after plan"
    for text in case.forbid_after:
        assert text not in after, f"case {case.id}: did not expect {text!r} in the after plan"


def test_case_docs_and_readme_match_the_results(results):
    for case in CASES:
        doc = (RESULTS_DIR.parent / "docs" / "cases" / f"{case.slug}.md").read_text(
            encoding="utf-8"
        )
        r = results.set_index("case_id").loc[case.id]
        assert fmt_x(r.speedup) in doc
    readme = (RESULTS_DIR.parent / "README.md").read_text(encoding="utf-8")
    if START in readme:
        assert results_table(results) in readme


def test_formatting():
    assert [fmt_ms(0.584), fmt_ms(16.28), fmt_ms(383.06), fmt_ms(7448.6)] == [
        "0.58 ms", "16.3 ms", "383 ms", "7.45 s"
    ]  # fmt: skip
    assert [fmt_x(28.4), fmt_x(5.66), fmt_x(663)] == ["28x", "5.7x", "663x"]
    assert [fmt_bytes(999_424), fmt_bytes(34_750_464)] == ["976 kB", "33.1 MB"]
