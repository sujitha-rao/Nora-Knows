"""A made-up handbook with the real one's layout, so tests need no copyrighted file."""

import hashlib
import json
import textwrap
from pathlib import Path

from nora.deadlines import RULES
from reportlab.pdfgen import canvas

CHART_PAGE = 24  # printed number of the page that is a picture of a chart


def write(path: Path) -> Path:
    """Create the PDF, with every deadline rule on its real page number."""
    rules: dict[int, list[str]] = {}
    for rule in RULES:
        rules.setdefault(rule.page, []).append(rule.quote)
    rules[34] = ["Call us at least two (2) business days in advance and we will arrange a ride."]

    rules[1] = ["Call Member Services at 1-866-329-4701."]

    page = canvas.Canvas(str(path))
    page.setTitle("Sample Member Handbook")
    for cover in ("Sample Member Handbook", "Helpful information"):
        page.setFont("Helvetica-Bold", 30)
        page.drawString(72, 700, cover)
        page.showPage()
    for number in range(1, 52):
        page.setFont("Helvetica", 12)
        page.drawString(300, 800, str(number))
        if number == CHART_PAGE:
            # Only lines, as in the real handbook, so the words must come from the transcript.
            for y in (600, 560, 520, 480):
                page.line(72, y, 540, y)
            page.showPage()
            continue
        page.setFont("Helvetica-Bold", 22)
        page.drawString(72, 750, f"Section {number}")
        page.setFont("Helvetica", 12)
        y = 700
        for paragraph in rules.get(number, ["Sample text for this page."]):
            for line in textwrap.wrap(paragraph, 80):
                page.drawString(72, y, line)
                y -= 16
            y -= 10
        page.showPage()
    page.save()
    return path


def write_transcripts(pdf: Path, path: Path) -> Path:
    """Write what the chart in the sample says, and where its three rows are."""
    chart = {
        "ages": [7, 8, 9],
        "left": 12.1,
        "width": 78.6,
        "lines": [100 * (841.89 - y) / 841.89 for y in (600, 560, 520, 480)],
    }
    lines = ["Sample screening chart", "At age 7 years: Vision.", "At age 8 years: Zinc."]
    data = {
        "handbook_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
        "pages": {CHART_PAGE + 2: [*lines, "At age 9 years: Hearing."]},
        "rows": {CHART_PAGE + 2: chart},
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return path
