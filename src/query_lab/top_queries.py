"""List the slowest queries recorded by pg_stat_statements (`make top`).

This is how the slow dashboard queries were found in the first place: pg_stat_statements
records every statement's call count and timing. Run `make bench` first to have some to show.
"""

from __future__ import annotations

from query_lab.config import connect

TOP_SQL = """
SELECT calls,
       ROUND(mean_exec_time::NUMERIC, 1) AS mean_ms,
       ROUND(total_exec_time::NUMERIC) AS total_ms,
       LEFT(REGEXP_REPLACE(query, '\\s+', ' ', 'g'), 70) AS query
FROM pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname = CURRENT_DATABASE())
  AND query ~* '^\\s*(--[^\\n]*\\n\\s*)*(SELECT|WITH)'
  AND query !~* '(pg_stat_statements|pg_class|EXPLAIN|pg_catalog|SHOW )'
ORDER BY mean_exec_time DESC
LIMIT %s
"""


def top(limit: int = 10) -> list[tuple]:
    with connect() as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_stat_statements")
        return conn.execute(TOP_SQL, [limit]).fetchall()


def main() -> None:
    rows = top()
    if not rows:
        print("pg_stat_statements has no dashboard queries yet; run `make bench` first.")
        return
    print(f"{'calls':>6} {'mean ms':>10} {'total ms':>10}  query")
    for calls, mean_ms, total_ms, query in rows:
        print(f"{calls:>6} {mean_ms:>10,} {total_ms:>10,}  {query}")


if __name__ == "__main__":
    main()
