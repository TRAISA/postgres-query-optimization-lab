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
    Case(
        id="02",
        slug="02_customer_history_index",
        title="Customer order history drill-down",
        technique="Composite covering B-tree index (INCLUDE)",
        problem=(
            "Clicking a customer opens their newest 50 orders. With no index on `customer_key`, "
            "PostgreSQL scans all ~600,000 orders and sorts the matches, so the drill-down gets "
            "slower as the business grows, even for a customer with a handful of orders."
        ),
        fix=(
            "A B-tree index on (customer_key, order_date DESC, order_id DESC) matches the "
            "query's filter and sort order, so the rows come out of the index already sorted and "
            "the scan stops after 50. `INCLUDE (status, total_amount)` stores the displayed "
            "columns in the index, so the query never visits the table (an index-only scan)."
        ),
        tradeoff=(
            "The index takes disk space, and every new order now updates it as well as the "
            "table, so inserts get slower; the write test below measures by how much. A wide "
            "covering index costs more here than a plain one would. Index-only scans "
            "also rely on regular VACUUM to keep the visibility map current, which autovacuum "
            "handles."
        ),
        write_table="fact_orders",
        expect_after=("Index Only Scan using ix_fact_orders_customer_history",),
        forbid_after=("Seq Scan",),
    ),
]

CASES_BY_ID = {case.id: case for case in CASES}
