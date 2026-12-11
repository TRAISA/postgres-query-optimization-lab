"""Headline numbers and charts for the case study, built from results/ (no database needed)."""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go

from query_lab.config import RESULTS_DIR
from query_lab.results import fmt_bytes, fmt_ms, fmt_x, load, nice_ceiling

NAVY, TEAL, GOLD, CORAL, SLATE = "#1B3A57", "#2A9D8F", "#E9C46A", "#E76F51", "#8D99AE"
BEFORE, AFTER = SLATE, TEAL
PAGE_BYTES = 8192
SHORT_TITLES = {  # chart labels on phones, where the full query names do not fit
    "01": "Revenue trend",
    "02": "Order history",
    "03": "Cohort matrix",
    "04": "Top products",
    "05": "Late orders",
    "06": "Event funnel",
}
FONT = dict(family="Segoe UI, system-ui, -apple-system, Roboto, Helvetica, Arial", size=13)


def plan_pages(case_id: str, variant: str) -> int:
    """Data pages (8 kB, from memory or disk) the whole query touched, from EXPLAIN BUFFERS."""
    text = (RESULTS_DIR / "plans" / f"{case_id}_{variant}.txt").read_text(encoding="utf-8")
    line = re.search(r"Buffers: shared ([^\n]+)", text).group(1)
    return sum(int(n) for n in re.findall(r"(?:hit|read)=(\d+)", line))


def plan_line(case_id: str, variant: str, pattern: str) -> str:
    """The first plan line matching a pattern, trimmed of costs, for a short excerpt."""
    text = (RESULTS_DIR / "plans" / f"{case_id}_{variant}.txt").read_text(encoding="utf-8")
    for line in text.splitlines():
        if re.search(pattern, line):
            line = re.sub(r"\s*\(cost=[^)]*\)", "", line.replace("->", "").strip())
            return re.sub(r"\(actual time=[\d.]+\.\.([\d.]+)", r"(time \1 ms", line)
    raise ValueError(f"no plan line matches {pattern!r} in case {case_id} {variant}")


def load_results() -> pd.DataFrame:
    df = load()
    df["label"] = df["case_id"] + " " + df["title"]
    df["short_label"] = df["case_id"] + " " + df["case_id"].map(SHORT_TITLES)
    df["pages_before"] = [plan_pages(c, "before") for c in df["case_id"]]
    df["pages_after"] = [plan_pages(c, "after") for c in df["case_id"]]
    return df


@dataclass(frozen=True)
class Headline:
    n_cases: int
    total_before_ms: float
    total_after_ms: float
    median_speedup: float
    best_title: str
    best_x: float
    worst_title: str
    worst_x: float
    slowest_title: str
    slowest_before_ms: float
    slowest_after_ms: float
    max_after_ms: float
    under_ms: float
    cohort_cells: int
    cohort_pages_before: int
    cohort_pages_after: int
    index_pages_before: int
    index_pages_after: int
    storage_bytes: float
    biggest_storage_bytes: float
    write_min_pct: float
    write_max_pct: float
    refresh_ms: float
    mv_rows: int
    funnel_x: float
    topn_x: float
    cohort_x: float


def headline(df: pd.DataFrame) -> Headline:
    by = df.set_index("case_id")
    best, worst = df.loc[df["speedup"].idxmax()], df.loc[df["speedup"].idxmin()]
    slowest = df.loc[df["before_median_ms"].idxmax()]
    writes = df["write_overhead_pct"].dropna()
    return Headline(
        n_cases=len(df),
        total_before_ms=df["before_median_ms"].sum(),
        total_after_ms=df["after_median_ms"].sum(),
        median_speedup=df["speedup"].median(),
        best_title=best.title,
        best_x=best.speedup,
        worst_title=worst.title,
        worst_x=worst.speedup,
        slowest_title=slowest.title,
        slowest_before_ms=slowest.before_median_ms,
        slowest_after_ms=slowest.after_median_ms,
        max_after_ms=df["after_median_ms"].max(),
        under_ms=nice_ceiling(df["after_median_ms"].max()),
        cohort_cells=int(by.loc["03", "after_rows"]),
        cohort_pages_before=int(by.loc["03", "pages_before"]),
        cohort_pages_after=int(by.loc["03", "pages_after"]),
        index_pages_before=int(by.loc["02", "pages_before"]),
        index_pages_after=int(by.loc["02", "pages_after"]),
        storage_bytes=df["extra_storage_bytes"].sum(),
        biggest_storage_bytes=df["extra_storage_bytes"].max(),
        write_min_pct=writes.min(),
        write_max_pct=writes.max(),
        refresh_ms=by.loc["01", "maintain_ms"],
        mv_rows=int(by.loc["01", "after_rows"]),
        funnel_x=by.loc["06", "speedup"],
        topn_x=by.loc["04", "speedup"],
        cohort_x=by.loc["03", "speedup"],
    )


def _style(fig: go.Figure, title: str, height: int) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, x=0.01, xanchor="left", font=dict(size=16, color=NAVY)),
        font=FONT,
        height=height,
        margin=dict(l=10, r=80, t=60, b=40),
        plot_bgcolor="white",
        paper_bgcolor="white",
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=1, xanchor="right"),
        bargap=0.25,
    )
    fig.update_xaxes(gridcolor="#e3e8ee", zeroline=False)
    fig.update_yaxes(autorange="reversed", ticksuffix="  ")
    return fig


def _pair_bars(df, before, after, text_before, text_after, x_title, title, ticks=None, height=380):
    fig = go.Figure()
    for name, col, text, color in [
        ("Before", before, text_before, BEFORE),
        ("After", after, text_after, AFTER),
    ]:
        fig.add_bar(
            y=df["label"], x=df[col], name=name, orientation="h", marker_color=color,
            text=text, textposition="outside", cliponaxis=False,
            hovertemplate="%{y}<br>" + name + ": %{text}<extra></extra>",
        )  # fmt: skip
    fig.update_layout(barmode="group")
    if ticks:  # log axis with one labelled tick per decade
        fig.update_xaxes(type="log", tickvals=list(ticks), ticktext=list(ticks.values()))
    fig.update_xaxes(title_text=x_title)
    return _style(fig, title, height)


MS_TICKS = {0.1: "0.1 ms", 1: "1 ms", 10: "10 ms", 100: "100 ms", 1000: "1 s", 10000: "10 s"}
MB_TICKS = {
    0.01: "10 kB", 0.1: "100 kB", 1: "1 MB", 10: "10 MB", 100: "100 MB",
    1000: "1 GB", 10000: "10 GB", 100000: "100 GB",
}  # fmt: skip


def latency(df: pd.DataFrame, h: Headline) -> go.Figure:
    return _pair_bars(
        df, "before_median_ms", "after_median_ms",
        [fmt_ms(v) for v in df["before_median_ms"]], [fmt_ms(v) for v in df["after_median_ms"]],
        "Median time per page load, warm (log scale)",
        f"Every dashboard query now answers in under {fmt_ms(h.under_ms)}",
        ticks=MS_TICKS,
    )  # fmt: skip


def data_read(df: pd.DataFrame, h: Headline) -> go.Figure:
    df = df.copy()
    for v in ("before", "after"):
        df[f"mb_{v}"] = df[f"pages_{v}"] * PAGE_BYTES / 1024**2
    return _pair_bars(
        df, "mb_before", "mb_after",
        [fmt_bytes(p * PAGE_BYTES) for p in df["pages_before"]],
        [fmt_bytes(p * PAGE_BYTES) for p in df["pages_after"]],
        "Data read per page load, from memory or disk (log scale)",
        "The fixes skip the work instead of doing it faster",
        ticks=MB_TICKS,
    )  # fmt: skip


def rewrites(df: pd.DataFrame, h: Headline) -> go.Figure:
    sub = df[df["case_id"].isin(["03", "04"])].copy()
    sub["before_s"], sub["after_s"] = sub["before_median_ms"] / 1000, sub["after_median_ms"] / 1000
    return _pair_bars(
        sub, "before_s", "after_s",
        [fmt_ms(v) for v in sub["before_median_ms"]], [fmt_ms(v) for v in sub["after_median_ms"]],
        "Median time per page load (seconds)",
        f"Reading the data once: {fmt_x(h.cohort_x)} and {fmt_x(h.topn_x)} faster",
        height=250,
    )  # fmt: skip
