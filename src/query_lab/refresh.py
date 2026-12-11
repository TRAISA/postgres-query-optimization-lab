"""Refresh the case 1 materialized view without blocking readers (`make refresh`).

Schedule this after each data load or hourly; see docs/refresh_strategy.md.
"""

from __future__ import annotations

import time

from query_lab.cases import CASES_BY_ID
from query_lab.config import connect

VIEW = "shop.mv_monthly_category_revenue"


def refresh() -> float:
    """Run case 1's maintain.sql. Returns the time taken in seconds."""
    with connect() as conn:
        if conn.execute("SELECT TO_REGCLASS(%s)", [VIEW]).fetchone()[0] is None:
            raise SystemExit(f"{VIEW} does not exist yet: run `make bench`, which creates it.")
        t0 = time.perf_counter()
        conn.execute(CASES_BY_ID["01"].sql("maintain"))
        return time.perf_counter() - t0


def main() -> None:
    print(f"refreshed {VIEW} concurrently in {refresh():.2f} s")


if __name__ == "__main__":
    main()
