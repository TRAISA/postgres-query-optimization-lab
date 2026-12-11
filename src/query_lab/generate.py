"""Build the MapleCart warehouse inside PostgreSQL.

All rows are made by SQL (`generate_series` and a seeded `random()`), so no data files are
needed and the same seed always gives the same data. Scale 1.0 gives about 590,000 orders,
1.5 million order lines and 4 million web events; CI tests use scale 0.01.

    uv run python -m query_lab.generate --seed 42 --scale 1.0
"""

from __future__ import annotations

import argparse
import time
from string import Template

from query_lab.config import SQL_DIR, connect

BASE_CUSTOMERS = 150_000
BASE_REPEAT_ORDERS = 450_000
BASE_EVENTS = 4_000_000
TABLES = [
    "dim_date",
    "dim_product_category",
    "dim_product",
    "dim_customer",
    "fact_orders",
    "fact_order_items",
    "web_events",
]


def sizes(scale: float) -> dict[str, int]:
    """Row targets for a scale factor."""
    return {
        "customers": max(200, round(BASE_CUSTOMERS * scale)),
        "repeat_orders": max(600, round(BASE_REPEAT_ORDERS * scale)),
        "events": max(5_000, round(BASE_EVENTS * scale)),
    }


def sql_files(folder: str) -> list:
    return sorted((SQL_DIR / folder).glob("*.sql"))


def build(seed: int = 42, scale: float = 1.0, database: str | None = None, quiet: bool = False):
    """Drop and rebuild the `shop` schema. Returns row counts per table."""
    params = {"seed": f"{(seed % 1000) / 1000:.3f}", **sizes(scale)}
    say = (lambda *a: None) if quiet else print
    started = time.perf_counter()
    # One session for everything: setseed() only holds for the session that called it.
    with connect(database) as conn:
        for path in sql_files("schema") + sql_files("generate"):
            t0 = time.perf_counter()
            conn.execute(Template(path.read_text(encoding="utf-8")).substitute(params))
            say(f"  {path.parent.name}/{path.name:<22} {time.perf_counter() - t0:6.1f}s")
        # Fresh statistics, and a visibility map so index-only scans can skip the table.
        conn.execute("RESET max_parallel_workers_per_gather")
        t0 = time.perf_counter()
        for table in TABLES:
            conn.execute(f"VACUUM (ANALYZE) shop.{table}")
        say(f"  vacuum analyze                {time.perf_counter() - t0:6.1f}s")
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM shop.{t}").fetchone()[0] for t in TABLES}
    say(f"built in {time.perf_counter() - started:.0f}s (seed {seed}, scale {scale})")
    for table, n in counts.items():
        say(f"  {table:<22} {n:>12,}")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--scale", type=float, default=1.0)
    args = parser.parse_args()
    build(args.seed, args.scale)


if __name__ == "__main__":
    main()
