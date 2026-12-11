"""Build the public case study: a static web page and a PDF, from the committed results.

    site/index.html                                    interactive page, ready for any static host
    site/postgres-query-optimization-case-study.pdf    the same content laid out for print
    docs/images/*.png                                  chart images for the README

The web page loads plotly.js from its CDN. The PDF and the images are rendered by headless
Chrome or Edge from versions with plotly.js inlined, so they need no network. Set CHROME_PATH
if the browser is not in a standard location.

Usage:
    python -m query_lab.report            # web page, PDF and README images
    python -m query_lab.report --no-pdf   # web page only
"""

from __future__ import annotations

import argparse
import html
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from string import Template

import pandas as pd
import plotly.offline
from plotly.graph_objects import Figure

from query_lab import charts
from query_lab.config import DOCS_DIR, PROJECT_ROOT
from query_lab.results import fmt_bytes, fmt_ms, fmt_x

SITE_DIR = PROJECT_ROOT / "site"
IMAGES_DIR = DOCS_DIR / "images"
PDF_NAME = "postgres-query-optimization-case-study.pdf"
REPO_URL = "https://github.com/TRAISA/postgres-query-optimization-lab"
LINKEDIN_URL = "https://www.linkedin.com/in/raisatariktapti/"
GITHUB_URL = "https://github.com/TRAISA"
PRINT_WIDTH = 700  # px: a US Letter page minus margins
PAGE = Template((Path(__file__).parent / "templates" / "case_study.html").read_text("utf-8"))

BROWSER_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
]
PRINT_HEIGHTS = {"latency": 320, "data_read": 300, "rewrites": 190}
SHORT_FIX = {
    "01": "Materialized view",
    "02": "Covering index",
    "03": "Query rewrite",
    "04": "Rewrite and date index",
    "05": "Partial index",
    "06": "Partitions and BRIN",
}
README_IMAGES = {"latency": "before_after.png", "data_read": "data_read.png"}
TITLE_CHARS_PER_LINE = 80  # at 14 px in a 700 px chart
UPKEEP = {
    "01": "Refresh after each load ({refresh} each)",
    "02": "None; autovacuum keeps index-only scans working",
    "03": "Keep the test that proves the results match",
    "04": "None",
    "05": "None; delivered orders leave the index",
    "06": "Create each month's partition in advance",
}


def _wrap_title(text: str, limit: int = TITLE_CHARS_PER_LINE) -> str:
    """Break a long chart title onto two lines at the last space before the limit."""
    if len(text) <= limit:
        return text
    cut = text.rfind(" ", 0, limit)
    return text[:cut] + "<br>" + text[cut + 1 :]


def _figures(df, h: charts.Headline, mode: str) -> dict[str, Figure]:
    """mode: 'web', 'print' (fixed width for the PDF) or 'image' (README pictures)."""
    figs = {
        "latency": charts.latency(df, h),
        "data_read": charts.data_read(df, h),
        "rewrites": charts.rewrites(df, h),
    }
    for name, fig in figs.items():
        if mode == "print":
            wrapped = _wrap_title(fig.layout.title.text)
            fig.update_layout(
                width=PRINT_WIDTH,
                height=PRINT_HEIGHTS[name],
                title_text=wrapped,
                title_font_size=14,
                margin_t=75 if "<br>" in wrapped else 50,
                font_size=11,
            )
        elif mode == "image":
            fig.update_layout(width=980, height=fig.layout.height + 10)
    return figs


# On phones the desktop layout does not fit: the web page re-wraps chart titles, swaps the long
# query names for short ones, moves the legend under the title, keeps every other axis tick and
# drops the axis title. Not used for the PDF, which has a fixed page width.
MOBILE_JS = Template("""<script>
window.addEventListener("load", function () {
  if (window.innerWidth >= 760) return;
  var maxChars = Math.max(24, Math.floor(window.innerWidth / 12));
  var SHORT = $short_labels;
  document.querySelectorAll(".js-plotly-plot").forEach(function (div) {
    var title = (div.layout && div.layout.title && div.layout.title.text) || "";
    var words = title.replace(/<br>/g, " ").split(" "), lines = [], line = "";
    words.forEach(function (w) {
      if ((line + " " + w).trim().length > maxChars) { lines.push(line.trim()); line = w; }
      else { line += " " + w; }
    });
    lines.push(line.trim());
    var update = {"title.text": lines.join("<br>"), "title.font.size": 14,
                  "margin.t": 44 + 20 * lines.length, "margin.r": 64, "font.size": 11,
                  "legend.x": 0, "legend.xanchor": "left", "legend.y": 1.0,
                  "legend.yanchor": "bottom", "xaxis.title.text": ""};
    var ticks = div.layout.xaxis.tickvals;
    if (ticks) {
      var step = Math.ceil(ticks.length / 3);  // about three upright labels fit a phone
      var keep = function (v, i) { return i % step === 0; };
      update["xaxis.tickangle"] = 0;
      update["xaxis.tickvals"] = ticks.filter(keep);
      update["xaxis.ticktext"] = div.layout.xaxis.ticktext.filter(keep);
    }
    Plotly.relayout(div, update);
    Plotly.restyle(div, {y: div.data.map(function (t) {
      return t.y.map(function (label) { return SHORT[label] || label; });
    })});
  });
});
</script>""")


def _chart_html(name: str, fig: Figure, static: bool) -> str:
    config = {"staticPlot": True} if static else {"displayModeBar": False, "responsive": True}
    # A fixed div id keeps the generated page identical from build to build.
    body = fig.to_html(
        full_html=False, include_plotlyjs=False, div_id=f"chart-{name}", config=config
    )
    return f'<div class="chart">{body}</div>'


def _table(head: list[str], rows: list[list[str]], numeric: set[int]) -> str:
    """An HTML table; the `numeric` columns are right-aligned."""
    cls = lambda i: ' class="num"' if i in numeric else ""  # noqa: E731
    th = "".join(f"<th{cls(i)}>{h}</th>" for i, h in enumerate(head))
    body = "".join(
        "<tr>"
        + "".join(f'<td{cls(i)} data-label="{head[i]}">{c}</td>' for i, c in enumerate(row))
        + "</tr>"
        for row in rows
    )
    return f'<table class="data"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>'


def _results_table(df) -> str:
    rows = [
        [
            r.case_id,
            html.escape(r.title),
            html.escape(r.technique),
            fmt_ms(r.before_median_ms),
            fmt_ms(r.after_median_ms),
            f"<b>{fmt_x(r.speedup)}</b>",
        ]
        for r in df.itertuples()
    ]
    head = ["#", "Dashboard query", "Fix", "Before", "After", "Speed-up"]
    return _table(head, rows, {3, 4, 5})


def _costs_table(df, h: charts.Headline) -> str:
    rows = []
    for r in df.itertuples():
        storage = "none" if r.extra_storage_bytes == 0 else fmt_bytes(r.extra_storage_bytes)
        build = "none" if r.case_id == "03" else fmt_ms(r.build_ms)
        writes = "no change" if pd.isna(r.write_overhead_pct) else f"+{r.write_overhead_pct:.0f}%"
        upkeep = UPKEEP[r.case_id].format(refresh=fmt_ms(h.refresh_ms))
        rows.append([r.case_id, SHORT_FIX[r.case_id], storage, build, writes, upkeep])
    head = ["#", "Fix", "Extra storage", "Build time", "Inserts", "Upkeep"]
    return _table(head, rows, {2, 3, 4})


def _explain_excerpt(h: charts.Headline) -> str:
    """Case 02 before and after: the scan node, how many rows it threw away, pages read."""
    lines = [
        "-- Before: three processes read every order and throw almost all of them away",
        charts.plan_line("02", "before", r"Seq Scan"),
        "  " + charts.plan_line("02", "before", r"Rows Removed by Filter"),
        f"  Pages read: {h.index_pages_before:,}",
        "",
        "-- After: the index holds this customer's rows, already sorted and with every column",
        charts.plan_line("02", "after", r"Index Only Scan"),
        "  " + charts.plan_line("02", "after", r"Heap Fetches"),
        f"  Pages read: {h.index_pages_after:,}",
    ]
    return '<pre class="plan">' + html.escape("\n".join(lines)) + "</pre>"


def build_html(mode: str = "web") -> str:
    """Render the case study as one HTML document. mode: 'web' or 'print'."""
    df = charts.load_results()
    h = charts.headline(df)
    static = mode != "web"
    short_labels = json.dumps(dict(zip(df["label"], df["short_label"], strict=True)))
    figs = {name: _chart_html(name, fig, static) for name, fig in _figures(df, h, mode).items()}
    if static:
        plotly_js = f'<script type="text/javascript">{plotly.offline.get_plotlyjs()}</script>'
    else:
        version = plotly.offline.get_plotlyjs_version()
        plotly_js = (
            f'<script src="https://cdn.plot.ly/plotly-{version}.min.js" charset="utf-8"></script>'
        )
    values = {
        "plotly_js": plotly_js,
        "pdf_name": PDF_NAME,
        "repo_url": REPO_URL,
        "linkedin_url": LINKEDIN_URL,
        "github_url": GITHUB_URL,
        "n_cases": str(h.n_cases),
        "total_before": fmt_ms(h.total_before_ms),
        "total_after": fmt_ms(h.total_after_ms),
        "median_x": fmt_x(h.median_speedup),
        "max_after": fmt_ms(h.max_after_ms),
        "under": fmt_ms(h.under_ms),
        "storage": fmt_bytes(h.storage_bytes),
        "best_title": html.escape(h.best_title.lower()),
        "best_x": fmt_x(h.best_x),
        "worst_title": html.escape(h.worst_title.lower()),
        "worst_x": fmt_x(h.worst_x),
        "slowest_title": html.escape(h.slowest_title.lower()),
        "slowest_before": fmt_ms(h.slowest_before_ms),
        "slowest_after": fmt_ms(h.slowest_after_ms),
        "cohort_cells": str(h.cohort_cells),
        "cohort_subqueries": f"{2 * h.cohort_cells:,}",
        "cohort_data_before": fmt_bytes(h.cohort_pages_before * charts.PAGE_BYTES),
        "cohort_data_after": fmt_bytes(h.cohort_pages_after * charts.PAGE_BYTES),
        "cohort_x": fmt_x(h.cohort_x),
        "topn_x": fmt_x(h.topn_x),
        "funnel_x": fmt_x(h.funnel_x),
        "index_pages_before": f"{h.index_pages_before:,}",
        "index_pages_after": f"{h.index_pages_after:,}",
        "biggest_storage": fmt_bytes(h.biggest_storage_bytes),
        "write_min": f"{h.write_min_pct:.0f}%",
        "write_max": f"{h.write_max_pct:.0f}%",
        "refresh": fmt_ms(h.refresh_ms),
        "mv_rows": str(h.mv_rows),
        "results_table": _results_table(df),
        "costs_table": _costs_table(df, h),
        "explain": _explain_excerpt(h),
        "body_class": "print" if mode == "print" else "web",
        "mobile_js": "" if static else MOBILE_JS.substitute(short_labels=short_labels),
        **{f"chart_{name}": chart for name, chart in figs.items()},
    }
    return PAGE.substitute(values)


def find_browser() -> str | None:
    """Locate Chrome or Edge for printing the PDF."""
    if os.getenv("CHROME_PATH"):
        return os.environ["CHROME_PATH"]
    for candidate in BROWSER_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
        if found := shutil.which(candidate):
            return found
    return None


def _headless(args: list[str], html_text: str) -> None:
    """Run headless Chrome/Edge on an HTML document, with a throwaway browser profile."""
    browser = find_browser()
    if browser is None:
        raise RuntimeError("Chrome or Edge not found; set CHROME_PATH or use --no-pdf")
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "page.html"
        page.write_text(html_text, encoding="utf-8")
        subprocess.run(
            [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                f"--user-data-dir={Path(tmp) / 'profile'}",
                "--virtual-time-budget=20000",
                *args,
                page.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=180,
        )


def print_pdf(html_text: str, pdf_path: Path) -> None:
    _headless(["--no-pdf-header-footer", f"--print-to-pdf={pdf_path}"], html_text)
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        raise RuntimeError(f"the browser did not write {pdf_path}")


def write_images() -> list[Path]:
    """PNG pictures of the main charts for the README."""
    df = charts.load_results()
    figs = _figures(df, charts.headline(df), "image")
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    js = f"<script>{plotly.offline.get_plotlyjs()}</script>"
    written = []
    for name, filename in README_IMAGES.items():
        fig = figs[name]
        doc = (
            f'<!doctype html><html><head><meta charset="utf-8">{js}'
            "<style>body{margin:0;background:#fff}</style></head><body>"
            f"{_chart_html(name, fig, static=True)}</body></html>"
        ).replace('class="chart"', "")
        path = IMAGES_DIR / filename
        size = f"--window-size={fig.layout.width},{fig.layout.height}"
        _headless([size, f"--screenshot={path}"], doc)
        written.append(path)
    return written


def build_site(out_dir: Path = SITE_DIR, pdf: bool = True) -> list[Path]:
    """Write the web page (and the PDF and README images) into place. Returns the files."""
    out_dir.mkdir(parents=True, exist_ok=True)
    index = out_dir / "index.html"
    index.write_text(build_html(), encoding="utf-8", newline="\n")
    written = [index]
    if pdf:
        pdf_path = out_dir / PDF_NAME
        print_pdf(build_html("print"), pdf_path)
        written += [pdf_path, *write_images()]
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the static case study (web page + PDF).")
    parser.add_argument("--no-pdf", action="store_true", help="skip the PDF and README images")
    args = parser.parse_args()
    pdf = not args.no_pdf
    if pdf and find_browser() is None:
        print("Chrome or Edge not found (set CHROME_PATH): building the web page only")
        pdf = False
    for path in build_site(pdf=pdf):
        print(f"wrote {path.relative_to(PROJECT_ROOT)} ({path.stat().st_size / 1024:,.0f} KB)")


if __name__ == "__main__":
    main()
