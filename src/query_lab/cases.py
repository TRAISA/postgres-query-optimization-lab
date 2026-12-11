"""The six optimization cases: what each dashboard query does, what was wrong and what fixed it.

The SQL lives in sql/cases/<slug>/: before.sql, after.sql, setup.sql (the fix), teardown.sql
(undo the fix), and optionally write.sql (a write test, always rolled back) and maintain.sql
(the upkeep the fix needs). The measured numbers come from `make bench`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from query_lab.config import CASES_DIR


@dataclass(frozen=True)
class Case:
    id: str
    slug: str
    title: str  # the dashboard element the query feeds
    technique: str
    problem: str
    fix: str
    tradeoff: str
    write_table: str | None = None  # table touched by write.sql; vacuumed after the write test
    retired: tuple[str, ...] = ()  # relations the fix replaces (not counted as extra storage)
    expect_after: tuple[str, ...] = ()  # text the after plan must contain
    forbid_after: tuple[str, ...] = ()  # text the after plan must not contain
    folder: Path = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "folder", CASES_DIR / self.slug)

    def sql(self, name: str) -> str | None:
        path = self.folder / f"{name}.sql"
        return path.read_text(encoding="utf-8") if path.exists() else None

    @property
    def label(self) -> str:
        return f"{self.id} {self.title}"


CASES: list[Case] = [
    Case(
        id="01",
        slug="01_monthly_revenue_mv",
        title="Monthly revenue by category",
        technique="Materialized view, refreshed concurrently",
        problem=(
            "The overview page's trend chart joins every order line to its order, date, product "
            "and category, then aggregates them, on every page load. The answer only changes "
            "when new orders arrive, yet the database recomputes it for every viewer."
        ),
        fix=(
            "Compute the chart's numbers once, in a materialized view of about 140 rows "
            "(23 months x 6 categories), and point the dashboard at it. A unique index on "
            "(month_start, category_name) allows `REFRESH MATERIALIZED VIEW CONCURRENTLY`, "
            "which rebuilds the view without blocking dashboards that are reading it."
        ),
        tradeoff=(
            "The numbers are only as fresh as the last refresh, and each refresh costs about as "
            "much as one run of the old query. For a monthly trend chart, a refresh every hour "
            "(or after each nightly load) is plenty; see `docs/refresh_strategy.md`. Inserts are "
            "not slowed down, because the view is not maintained row by row."
        ),
        expect_after=("Scan on mv_monthly_category_revenue",),
        forbid_after=("fact_order_items",),
    ),
]

CASES_BY_ID = {case.id: case for case in CASES}
