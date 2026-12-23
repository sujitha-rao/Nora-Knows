"""A made-up handbook with the real one's layout, so tests need no copyrighted file."""

import textwrap
from pathlib import Path

from nora.deadlines import RULES
from reportlab.pdfgen import canvas


def write(path: Path) -> Path:
    """Create the PDF, with every deadline rule on its real page number."""
    rules: dict[int, list[str]] = {}
    for rule in RULES:
        rules.setdefault(rule.page, []).append(rule.quote)
    rules[34] = ["Call us at least two (2) business days in advance and we will arrange a ride."]

    page = canvas.Canvas(str(path))
    page.setTitle("Sample Member Handbook")
    for cover in ("Sample Member Handbook", "Helpful information"):
        page.setFont("Helvetica-Bold", 30)
        page.drawString(72, 700, cover)
        page.showPage()
    for number in range(1, 52):
        page.setFont("Helvetica", 12)
        page.drawString(300, 800, str(number))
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
