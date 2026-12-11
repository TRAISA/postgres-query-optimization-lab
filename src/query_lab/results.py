"""Load the benchmark results into one table per case, and format numbers for people."""

from __future__ import annotations

import pandas as pd

from query_lab.cases import CASES
from query_lab.config import RESULTS_DIR


def load() -> pd.DataFrame:
    """One row per case: before/after timings, speed-up and the measured cost of the fix."""
    bench = pd.read_csv(RESULTS_DIR / "benchmark.csv", dtype={"case_id": str})
    costs = pd.read_csv(RESULTS_DIR / "tradeoffs.csv", dtype={"case_id": str})
    wide = bench.pivot(index="case_id", columns="variant")
    wide.columns = [f"{variant}_{col}" for col, variant in wide.columns]
    df = wide.reset_index().merge(costs, on="case_id", how="left")
    meta = pd.DataFrame(
        [{"case_id": c.id, "title": c.title, "technique": c.technique} for c in CASES]
    )
    df = meta.merge(df, on="case_id", how="inner")
    df["speedup"] = df["before_median_ms"] / df["after_median_ms"]
    df["write_overhead_pct"] = (df["write_after_ms"] / df["write_before_ms"] - 1) * 100
    return df.sort_values("case_id").reset_index(drop=True)


def fmt_ms(ms: float) -> str:
    """0.59 ms, 4.2 ms, 405 ms, 7.48 s."""
    if ms >= 1000:
        return f"{ms / 1000:.2f} s"
    if ms >= 100:
        return f"{ms:,.0f} ms"
    if ms >= 10:
        return f"{ms:.1f} ms"
    return f"{ms:.2f} ms"


def nice_ceiling(ms: float) -> float:
    """The next round number above a time, for 'under 400 ms' style claims."""
    scale = 10 ** (len(str(int(ms))) - 1)
    for step in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if step * scale > ms:
            return step * scale
    return 10 * scale


def fmt_x(ratio: float) -> str:
    """29x, 5.7x."""
    return f"{ratio:,.0f}x" if ratio >= 10 else f"{ratio:.1f}x"


def fmt_bytes(n: float) -> str:
    """Signed sizes in kB/MB/GB: 77.5 GB, 18.2 MB, 600 kB, -1.0 MB."""
    if abs(n) >= 1024**3:
        return f"{n / 1024**3:,.1f} GB"
    if abs(n) >= 1024**2:
        return f"{n / 1024**2:,.1f} MB"
    if abs(n) >= 1024:
        return f"{n / 1024:,.0f} kB"
    return f"{n:,.0f} B"
