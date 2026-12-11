"""Data-quality checks on the generated warehouse (tiny scale)."""

from __future__ import annotations

from datetime import date

import pytest

from query_lab.generate import build, sizes
from tests.helpers import TEST_DB, TEST_SCALE, TEST_SEED

pytestmark = pytest.mark.db


def one(db, sql: str):
    return db.execute(sql).fetchone()[0]


def test_sizes_scale_linearly():
    assert sizes(1.0) == {"customers": 150_000, "repeat_orders": 450_000, "events": 4_000_000}
    assert sizes(0.5)["events"] == 2_000_000


def test_every_table_is_populated(db):
    for table, minimum in [
        ("dim_date", 730), ("dim_product_category", 6), ("dim_product", 1200),
        ("dim_customer", 1500), ("fact_orders", 5000), ("fact_order_items", 10000),
        ("web_events", 40000),
    ]:  # fmt: skip
        assert one(db, f"SELECT COUNT(*) FROM shop.{table}") >= minimum, table


def test_same_seed_gives_identical_data(db):
    fingerprint = (
        """SELECT md5(string_agg(o::TEXT, ',' ORDER BY order_id)) FROM shop.fact_orders o"""
    )
    first = one(db, fingerprint)
    build(seed=TEST_SEED, scale=TEST_SCALE, database=TEST_DB, quiet=True)
    assert one(db, fingerprint) == first


def test_keys_and_references_are_consistent(db):
    assert (
        one(
            db,
            """SELECT COUNT(*) FROM shop.fact_order_items i
                      LEFT JOIN shop.fact_orders o USING (order_id) WHERE o.order_id IS NULL""",
        )
        == 0
    )
    assert (
        one(
            db,
            """SELECT COUNT(*) FROM shop.fact_orders o
                      LEFT JOIN shop.dim_customer c USING (customer_key)
                      WHERE c.customer_key IS NULL""",
        )
        == 0
    )
    assert (
        one(
            db,
            """SELECT COUNT(*) FROM shop.fact_order_items i
                      LEFT JOIN shop.dim_product p USING (product_key)
                      WHERE p.product_key IS NULL""",
        )
        == 0
    )
    assert (
        one(
            db,
            """SELECT COUNT(*) FROM shop.fact_orders o
                      LEFT JOIN shop.dim_date d ON d.full_date = o.order_date
                      WHERE d.date_key IS NULL""",
        )
        == 0
    )


def test_order_totals_match_their_lines(db):
    assert (
        one(
            db,
            """SELECT COUNT(*) FROM shop.fact_orders o
                      JOIN (SELECT order_id, SUM(line_amount) AS s FROM shop.fact_order_items
                            GROUP BY order_id) l USING (order_id)
                      WHERE l.s <> o.total_amount""",
        )
        == 0
    )


def test_every_customer_orders_on_signup_day(db):
    assert (
        one(
            db,
            """SELECT COUNT(*) FROM shop.dim_customer c WHERE NOT EXISTS (
                        SELECT 1 FROM shop.fact_orders o
                        WHERE o.customer_key = c.customer_key AND o.order_date = c.signup_date)""",
        )
        == 0
    )
    assert (
        one(
            db,
            "SELECT COUNT(*) FROM shop.dim_customer "
            "WHERE cohort_month <> DATE_TRUNC('month', signup_date)",
        )
        == 0
    )


def test_dates_stay_in_the_data_period(db):
    lo, hi = db.execute("SELECT MIN(order_date), MAX(order_date) FROM shop.fact_orders").fetchone()
    assert lo >= date(2025, 1, 1) and hi <= date(2026, 11, 30)
    lo, hi = db.execute("SELECT MIN(event_time), MAX(event_time) FROM shop.web_events").fetchone()
    assert lo.date() >= date(2025, 1, 1) and hi.date() <= date(2026, 11, 30)


def test_events_are_appended_in_time_order(db):
    # BRIN (case 06) relies on this: event_id order and event_time order agree.
    assert (
        one(
            db,
            """SELECT COUNT(*) FROM (
                        SELECT event_time < LAG(event_time) OVER (ORDER BY event_id) AS back
                        FROM shop.web_events) s WHERE back""",
        )
        == 0
    )


def test_injected_patterns(db):
    # Only recent orders are still in transit, and some of them are already late (case 05).
    shipped, late, oldest = db.execute(
        """SELECT COUNT(*), COUNT(*) FILTER (WHERE estimated_delivery_date < DATE '2026-11-30'),
                  MIN(order_date) FROM shop.fact_orders WHERE status = 'shipped'"""
    ).fetchone()
    total = one(db, "SELECT COUNT(*) FROM shop.fact_orders")
    assert 0.01 < shipped / total < 0.12 and late > 0 and oldest > date(2026, 11, 20)
    # Loyal customers: low customer keys have long order histories (case 02).
    assert one(db, "SELECT COUNT(*) FROM shop.fact_orders WHERE customer_key = 1") >= 5
    # Holiday peak: December 2025 beats October 2025.
    dec, oct_ = db.execute(
        """SELECT COUNT(*) FILTER (WHERE order_date BETWEEN '2025-12-01' AND '2025-12-31'),
                  COUNT(*) FILTER (WHERE order_date BETWEEN '2025-10-01' AND '2025-10-31')
           FROM shop.fact_orders"""
    ).fetchone()
    assert dec > oct_
    # Cancelled orders are rare and never delivered.
    assert (
        one(
            db,
            "SELECT COUNT(*) FROM shop.fact_orders "
            "WHERE status = 'cancelled' AND delivered_date IS NOT NULL",
        )
        == 0
    )
