"""Write docs/cases/*.md and the README results table from the benchmark results."""

from __future__ import annotations

import re

import pandas as pd

from query_lab.cases import CASES, Case
from query_lab.config import DOCS_DIR, PROJECT_ROOT, RESULTS_DIR
from query_lab.results import fmt_bytes, fmt_ms, fmt_x, load

README = PROJECT_ROOT / "README.md"
START, END = "<!-- results:start -->", "<!-- results:end -->"


def strip_comments(sql: str) -> str:
    return "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))


def write_label(case: Case) -> str:
    """'Insert 20,000 new orders' from the write test's first comment line."""
    match = re.search(r"Write test: (.+?) \(", case.sql("write") or "")
    return match.group(1)[0].upper() + match.group(1)[1:] if match else "Write test"


def cost_rows(case: Case, r: pd.Series) -> list[str]:
    rows = [f"| Build time (`setup.sql`) | {fmt_ms(r.build_ms)} |"]
    if case.sql("setup").strip().startswith("-- A pure rewrite"):
        rows = ["| New database objects | none |"]
    else:
        detail = f" ({case.retired[0]} replaced)" if case.retired else ""
        rows.append(f"| Extra storage | {fmt_bytes(r.extra_storage_bytes)}{detail} |")
    if pd.notna(r.write_before_ms):
        rows.append(
            f"| {write_label(case)} | {fmt_ms(r.write_before_ms)} before, "
            f"{fmt_ms(r.write_after_ms)} after ({r.write_overhead_pct:+.0f}%) |"
        )
    if pd.notna(r.maintain_ms):
        rows.append(f"| Refresh (`maintain.sql`) | {fmt_ms(r.maintain_ms)} |")
    return rows


def case_doc(case: Case, r: pd.Series) -> str:
    before_sql, after_sql = case.sql("before").strip(), case.sql("after").strip()
    plan = lambda v: (RESULTS_DIR / "plans" / f"{case.id}_{v}.txt").read_text(encoding="utf-8")  # noqa: E731
    same_query = strip_comments(before_sql) == strip_comments(after_sql)
    lines = [
        f"# Case {case.id}: {case.title}",
        "",
        f"**Technique:** {case.technique}  ",
        f"**Result:** {fmt_ms(r.before_median_ms)} → {fmt_ms(r.after_median_ms)} median "
        f"(**{fmt_x(r.speedup)} faster**), with the same {int(r.after_rows)} rows "
        "before and after.",
        "",
        "## Problem",
        "",
        case.problem,
        "",
        "```sql",
        before_sql,
        "```",
        "",
        "### Plan before",
        "",
        "```text",
        plan("before").rstrip(),
        "```",
        "",
        "## Fix",
        "",
        case.fix,
        "",
        "```sql",
        case.sql("setup").strip(),
        "```",
        "",
    ]
    if not same_query:
        lines += ["The dashboard query after the fix:", "", "```sql", after_sql, "```", ""]
    lines += [
        "### Plan after",
        "",
        "```text",
        plan("after").rstrip(),
        "```",
        "",
        "## Timing",
        "",
        "| | Runs | Median | p95 |",
        "|---|---:|---:|---:|",
        *[
            f"| {v.title()} | {int(r[f'{v}_runs'])} | {fmt_ms(r[f'{v}_median_ms'])} | "
            f"{fmt_ms(r[f'{v}_p95_ms'])} |"
            for v in ("before", "after")
        ],
        "",
        "## Trade-off",
        "",
        case.tradeoff,
        "",
        "| Cost of the fix | Measured |",
        "|---|---|",
        *cost_rows(case, r),
        "",
        "_Measured by `make bench` on the machine described in "
        "[results/machine.md](../../results/machine.md)._",
        "",
    ]
    return "\n".join(lines)


def results_table(df: pd.DataFrame) -> str:
    lines = [
        "| # | Dashboard query | Fix | Before | After | Speed-up |",
        "|---|---|---|---:|---:|---:|",
    ]
    for case, (_, r) in zip(CASES, df.iterrows(), strict=True):
        link = f"[{r.title}](docs/cases/{case.slug}.md)"
        lines.append(
            f"| {r.case_id} | {link} | {r.technique} | {fmt_ms(r.before_median_ms)} | "
            f"{fmt_ms(r.after_median_ms)} | **{fmt_x(r.speedup)}** |"
        )
    return "\n".join(lines)


def write_all() -> None:
    df = load()
    folder = DOCS_DIR / "cases"
    folder.mkdir(parents=True, exist_ok=True)
    by_id = {c.id: c for c in CASES}
    for _, r in df.iterrows():
        case = by_id[r.case_id]
        (folder / f"{case.slug}.md").write_text(case_doc(case, r), encoding="utf-8", newline="\n")
    text = README.read_text(encoding="utf-8")
    if START in text and len(df) == len(CASES):
        head, rest = text.split(START, 1)
        _, tail = rest.split(END, 1)
        block = f"{START}\n{results_table(df)}\n{END}"
        README.write_text(head + block + tail, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write_all()
