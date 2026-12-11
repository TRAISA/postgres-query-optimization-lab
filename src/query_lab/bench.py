"""Benchmark every case before and after its fix.

For each case: time the slow query, apply the fix, time the fast query, check that both return
exactly the same rows, measure the fix's cost (build time, extra storage, write overhead), then
undo the fix. Each query gets one warm-up run (dropped), then up to 15 timed runs, stopping
early after 30 seconds once 5 runs are done. Timings are wall-clock from the client: what a
dashboard waits for.

Writes results/benchmark.csv, results/tradeoffs.csv, results/plans/, results/machine.md,
docs/cases/*.md and the results table in README.md. The database is left with every fix
applied, as it would be in production.

    uv run python -m query_lab.bench               # all cases
    uv run python -m query_lab.bench --case 02     # one case; other cases' results are kept
"""

from __future__ import annotations

import argparse
import os
import platform
import statistics
import time
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import pandas as pd
import psycopg

from query_lab.cases import CASES, CASES_BY_ID, Case
from query_lab.config import PROJECT_ROOT, RESULTS_DIR, connect

MAX_RUNS = 15
MIN_RUNS = 5
BUDGET_S = 30.0
WRITE_RUNS = 9
PLANS_DIR = RESULTS_DIR / "plans"
BENCH_CSV = RESULTS_DIR / "benchmark.csv"
TRADEOFFS_CSV = RESULTS_DIR / "tradeoffs.csv"
SETTINGS = [
    "server_version",
    "shared_buffers",
    "work_mem",
    "effective_cache_size",
    "random_page_cost",
    "jit",
    "max_parallel_workers_per_gather",
]


@dataclass
class Timing:
    case_id: str
    variant: str
    runs: int
    median_ms: float
    p95_ms: float
    min_ms: float
    max_ms: float
    rows: int


@dataclass
class Tradeoff:
    case_id: str
    build_ms: float
    extra_storage_bytes: int
    new_objects: str
    write_before_ms: float | None
    write_after_ms: float | None
    maintain_ms: float | None


def run_timed(conn: psycopg.Connection, sql: str) -> tuple[list[float], list[tuple]]:
    """Warm-up run (dropped), then timed runs. Returns the timings and the result rows."""
    conn.execute(sql).fetchall()
    runs: list[float] = []
    rows: list[tuple] = []
    started = time.perf_counter()
    while len(runs) < MAX_RUNS and (
        len(runs) < MIN_RUNS or time.perf_counter() - started < BUDGET_S
    ):
        t0 = time.perf_counter()
        rows = conn.execute(sql).fetchall()
        runs.append((time.perf_counter() - t0) * 1000)
    return runs, rows


def summarise(case_id: str, variant: str, runs: list[float], rows: int) -> Timing:
    p95 = statistics.quantiles(runs, n=20, method="inclusive")[18] if len(runs) > 1 else runs[0]
    return Timing(
        case_id, variant, len(runs), round(statistics.median(runs), 3), round(p95, 3),
        round(min(runs), 3), round(max(runs), 3), rows,
    )  # fmt: skip


def explain(conn: psycopg.Connection, sql: str) -> str:
    rows = conn.execute(f"EXPLAIN (ANALYZE, BUFFERS) {sql}").fetchall()
    return "\n".join(r[0] for r in rows) + "\n"


def time_write(conn: psycopg.Connection, sql: str, table: str) -> float:
    """Median time of the write test. Each run is rolled back, then the table is vacuumed."""
    runs = []
    for _ in range(WRITE_RUNS + 1):
        with conn.transaction(force_rollback=True):
            t0 = time.perf_counter()
            conn.execute(sql)
            runs.append((time.perf_counter() - t0) * 1000)
    conn.execute(f"VACUUM shop.{table}")
    return round(statistics.median(runs[1:]), 3)


def relation_sizes(conn: psycopg.Connection) -> dict[int, tuple[str, int]]:
    """oid -> (name, bytes) for every table, index and materialized view in the shop schema."""
    rows = conn.execute(
        """SELECT c.oid, c.relname, pg_relation_size(c.oid)
           FROM pg_class AS c JOIN pg_namespace AS n ON n.oid = c.relnamespace
           WHERE n.nspname = 'shop' AND c.relkind IN ('r', 'i', 'm')"""
    ).fetchall()
    return {oid: (name, size) for oid, name, size in rows}


def run_case(conn: psycopg.Connection, case: Case) -> tuple[list[Timing], Tradeoff]:
    print(f"case {case.label}")
    before_sql, after_sql = case.sql("before"), case.sql("after")

    runs, before_rows = run_timed(conn, before_sql)
    before = summarise(case.id, "before", runs, len(before_rows))
    plan_before = explain(conn, before_sql)
    print(f"  before  {before.median_ms:10.2f} ms median ({before.runs} runs)")
    write_sql = case.sql("write")
    write_before = time_write(conn, write_sql, case.write_table) if write_sql else None

    sizes_before = relation_sizes(conn)
    t0 = time.perf_counter()
    conn.execute(case.sql("setup"))
    build_ms = round((time.perf_counter() - t0) * 1000, 1)
    new = [v for oid, v in relation_sizes(conn).items() if oid not in sizes_before]
    retired = sum(
        conn.execute("SELECT pg_total_relation_size(%s::regclass)", [name]).fetchone()[0]
        for name in case.retired
    )
    extra = sum(size for _, size in new) - retired
    biggest = sorted(new, key=lambda kv: -kv[1])
    new_objects = "; ".join(f"{name} {size}" for name, size in biggest[:3])
    if len(biggest) > 3:
        new_objects += f"; +{len(biggest) - 3} more"

    runs, after_rows = run_timed(conn, after_sql)
    after = summarise(case.id, "after", runs, len(after_rows))
    plan_after = explain(conn, after_sql)
    if before_rows != after_rows:
        raise SystemExit(f"case {case.id}: before and after return different rows")
    print(f"  after   {after.median_ms:10.2f} ms median ({after.runs} runs), same rows: yes")

    write_after = time_write(conn, write_sql, case.write_table) if write_sql else None
    maintain_sql = case.sql("maintain")
    maintain_ms = None
    if maintain_sql:
        runs = []
        for _ in range(3):
            t0 = time.perf_counter()
            conn.execute(maintain_sql)
            runs.append((time.perf_counter() - t0) * 1000)
        maintain_ms = round(statistics.median(runs), 1)
    conn.execute(case.sql("teardown"))

    PLANS_DIR.mkdir(parents=True, exist_ok=True)
    (PLANS_DIR / f"{case.id}_before.txt").write_text(plan_before, encoding="utf-8", newline="\n")
    (PLANS_DIR / f"{case.id}_after.txt").write_text(plan_after, encoding="utf-8", newline="\n")
    tradeoff = Tradeoff(
        case.id, build_ms, extra, new_objects, write_before, write_after, maintain_ms
    )
    return [before, after], tradeoff


def merge_csv(path, items: list, case_ids: set[str]) -> None:
    """Replace the rows of the cases just run, keep every other case's earlier results."""
    new = pd.DataFrame([asdict(i) for i in items])
    if path.exists():
        old = pd.read_csv(path, dtype={"case_id": str})
        new = pd.concat([old[~old["case_id"].isin(case_ids)], new], ignore_index=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = ["case_id", "variant"] if "variant" in new else ["case_id"]
    new.sort_values(keys).to_csv(path, index=False, lineterminator="\n")


def host_description() -> str:
    """'Windows 11, Intel(R) Core(TM) i7-..., 24 logical CPUs' on Windows, Linux and macOS."""
    system, cpu = platform.system(), platform.processor() or platform.machine()
    if system == "Windows":
        build = int(platform.version().split(".")[-1])
        system = f"Windows {'11' if build >= 22000 else platform.release()}"
        try:
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            )
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    elif system == "Linux":
        lines = Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines()
        cpu = next((x.split(":", 1)[1].strip() for x in lines if x.startswith("model name")), cpu)
    return f"{system}, {cpu}, {os.cpu_count()} logical CPUs"


def machine_report(conn: psycopg.Connection) -> str:
    conn.execute("SET pg_stat_statements.track = 'none'")  # keep bookkeeping out of `make top`
    settings = {s: conn.execute(f"SHOW {s}").fetchone()[0] for s in SETTINGS}
    counts = conn.execute(
        """SELECT (SELECT COUNT(*) FROM shop.fact_orders),
                  (SELECT COUNT(*) FROM shop.fact_order_items),
                  (SELECT COUNT(*) FROM shop.web_events),
                  (SELECT COUNT(*) FROM shop.dim_customer)"""
    ).fetchone()
    lines = [
        "# Benchmark machine and settings",
        "",
        "Timings depend on hardware and caching, so compare the before/after ratio rather than",
        "the absolute numbers. Every query runs warm: one dropped warm-up run, then up to",
        f"{MAX_RUNS} timed runs ({MIN_RUNS} minimum, stopping after {BUDGET_S:.0f} s).",
        "",
        f"- Run date: {date.today().isoformat()}",
        f"- Host: {host_description()}",
        "- PostgreSQL runs in Docker (postgres:16-alpine); docker-compose.yml fixes the settings",
        f"- Data: {counts[0]:,} orders, {counts[1]:,} order lines, {counts[2]:,} web events, "
        f"{counts[3]:,} customers (seed 42, scale 1.0)",
        "",
        "| Setting | Value |",
        "|---|---|",
        *[f"| `{k}` | {v} |" for k, v in settings.items()],
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark the cases before and after their fix")
    parser.add_argument("--case", action="append", help="case id, e.g. 02 (repeatable)")
    args = parser.parse_args()
    selected = [CASES_BY_ID[c.zfill(2)] for c in args.case] if args.case else CASES

    timings: list[Timing] = []
    tradeoffs: list[Tradeoff] = []
    with connect() as conn:
        conn.execute("SET application_name = 'query_lab.bench'")
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_stat_statements")
        conn.execute("SELECT pg_stat_statements_reset()")
        for case in CASES:  # start from the unoptimized database
            conn.execute(case.sql("teardown"))
        for case in selected:
            results, tradeoff = run_case(conn, case)
            timings += results
            tradeoffs.append(tradeoff)
        print("applying every fix, so the database is left optimized")
        for case in CASES:
            conn.execute(case.sql("setup"))
        RESULTS_DIR.joinpath("machine.md").write_text(
            machine_report(conn), encoding="utf-8", newline="\n"
        )

    ids = {case.id for case in selected}
    merge_csv(BENCH_CSV, timings, ids)
    merge_csv(TRADEOFFS_CSV, tradeoffs, ids)
    from query_lab import docs  # imported late: docs reads the CSVs written above

    docs.write_all()
    print(f"wrote {BENCH_CSV.relative_to(PROJECT_ROOT)}, docs/cases/ and the README table")


if __name__ == "__main__":
    main()
