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
    Case(
        id="03",
        slug="03_cohort_retention_rewrite",
        title="Cohort retention matrix",
        technique="Rewrite: CTEs and a window function instead of correlated subqueries",
        problem=(
            "The retention heatmap was written the obvious way: one correlated subquery for "
            "each cell's cohort size and another for its active customers. PostgreSQL runs "
            "them once per cell, so the orders table is scanned about 60 times per page load."
        ),
        fix=(
            "Read the orders once. A `customers` CTE tags each customer with their cohort and "
            "gets the cohort size from `COUNT(*) OVER (PARTITION BY cohort_month)`, an "
            "`activity` CTE lists each customer's active months (only the 7 months the matrix "
            "shows), and a `grid` CTE lists every cell so empty cells still show 0. A single "
            "GROUP BY then fills the matrix."
        ),
        tradeoff=(
            "No storage or write cost: the database is unchanged. The cost is in maintenance: "
            "the rewrite is longer than the naive version, so it is kept in version control "
            "with a test that checks it returns exactly the same matrix."
        ),
        expect_after=("WindowAgg",),
        forbid_after=("SubPlan",),
    ),
    Case(
        id="04",
        slug="04_top_products_window",
        title="Top 5 products per category",
        technique="ROW_NUMBER() window plus a supporting index",
        problem=(
            "The 'top sellers' widget uses a correlated LIMIT subquery: for each of the 6 "
            "categories it joins all 1.5 million order lines to their orders and products, "
            "filters to the last 30 days and keeps the top 5. The same order data is read six "
            "times."
        ),
        fix=(
            "Aggregate the last 30 days of revenue per product once, then rank products inside "
            "each category with `ROW_NUMBER() OVER (PARTITION BY category ORDER BY revenue DESC)` "
            "and keep ranks 1 to 5. A supporting B-tree index on `fact_orders(order_date)` finds "
            "the last 30 days of orders without scanning the table. The order lines are still "
            "scanned, but once instead of six times."
        ),
        tradeoff=(
            "The rewrite is free. The date index costs disk space and some time on every "
            "insert (see the write test), but most date-filtered dashboard queries can use it, "
            "so it pays for itself beyond this one widget."
        ),
        write_table="fact_orders",
        expect_after=("WindowAgg", "ix_fact_orders_order_date"),
        forbid_after=("SubPlan",),
    ),
    Case(
        id="05",
        slug="05_late_orders_partial_index",
        title="Late open orders list",
        technique="Partial index on in-transit orders",
        problem=(
            "The operations page lists in-transit orders that are past their estimated delivery "
            "date. Only about 5% of orders are in transit at any time, but with no suitable "
            "index every load scans the whole orders table and sorts the matches."
        ),
        fix=(
            "A partial index on (estimated_delivery_date, order_id) `WHERE status = 'shipped'` "
            "holds only in-transit orders, already in the list's sort order. Delivered orders "
            "drop out of it, so it stays small however large the table grows."
        ),
        tradeoff=(
            "The index is a fraction of the size of a full one, but new orders arrive in transit, "
            "so each insert still updates it (see the write test). It only helps queries whose "
            "WHERE clause matches `status = 'shipped'`; the planner ignores it for anything else."
        ),
        write_table="fact_orders",
        expect_after=("ix_fact_orders_in_transit_eta",),
        forbid_after=("Seq Scan",),
    ),
    Case(
        id="06",
        slug="06_event_funnel_partitioning",
        title="Daily storefront funnel",
        technique="Monthly range partitioning plus a BRIN index",
        problem=(
            "The marketing page shows the daily funnel (page views to purchases) for the last "
            "14 days. `web_events` is one 4-million-row table, so every load scans 23 months of "
            "events to use two weeks. The query gets slower every month as history piles up."
        ),
        fix=(
            "Store events in one partition per month. The query does not change: PostgreSQL "
            "skips every partition outside the date range (partition pruning) and reads only "
            "November. Events arrive in time order, so a BRIN index on `event_time`, which keeps "
            "one tiny summary per block range, then skips the first half of November too."
        ),
        tradeoff=(
            "A one-off migration that copies the table. The primary key must include the "
            "partition key, so it becomes (event_id, event_time), a wider index that accounts for "
            "most of the extra storage below. Each month needs its partition "
            "created in advance (a default partition catches anything unexpected). In return, "
            "deleting old history becomes `DROP TABLE` on a partition instead of a slow DELETE, "
            "and the BRIN index is a tiny fraction of the size a B-tree on event_time would be."
        ),
        write_table="web_events",
        retired=("shop.web_events_unpartitioned",),
        expect_after=("web_events_2026_11", "event_time_idx"),
        forbid_after=("web_events_2026_10", "web_events_2025_01"),
    ),
]

CASES_BY_ID = {case.id: case for case in CASES}
