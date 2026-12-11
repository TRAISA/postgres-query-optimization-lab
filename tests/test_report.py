"""The committed case study must match the committed results (no database needed)."""

from __future__ import annotations

import re

from query_lab.report import IMAGES_DIR, PDF_NAME, README_IMAGES, SITE_DIR, build_html


def test_committed_page_matches_the_results():
    committed = (SITE_DIR / "index.html").read_text(encoding="utf-8")
    assert committed == build_html(), "site/index.html is stale: run `make report`"


def test_page_has_every_section_and_no_unfilled_placeholders():
    page = build_html()
    for heading in ("The business problem", "Key findings", "What the measurements show",
                    "Recommendations", "How it's built"):  # fmt: skip
        assert heading in page
    assert not re.search(r"\$[a-z_]+", page.split("<script", 1)[0])
    assert page.count('class="js-plotly-plot"') == 0  # plotly adds this class in the browser
    assert page.count('id="chart-') == 3


def test_print_version_needs_no_network():
    page = build_html("print")
    assert "<script src=" not in page  # plotly.js is inlined, not loaded from the CDN
    assert page.count('{"staticPlot": true') == 3


def test_pdf_and_readme_images_are_committed():
    assert (SITE_DIR / PDF_NAME).stat().st_size > 50_000
    for filename in README_IMAGES.values():
        assert (IMAGES_DIR / filename).stat().st_size > 5_000
