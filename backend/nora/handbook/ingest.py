"""Turn the handbook PDF into structured pages. Run: python -m nora.handbook.ingest

A missing PDF is downloaded first. If Aetna's site refuses, save it with a browser and add its path.
"""

import hashlib
import json
import logging
import re
import sys
from pathlib import Path

import pdfplumber

from nora.config import get_settings
from nora.handbook import download
from nora.handbook.models import ChartRow, Handbook, Page, Section

log = logging.getLogger(__name__)

SECTION_TITLE_MIN_SIZE = 18  # points; section titles are 22 pt, body text is 12 pt
SUBSECTION_MIN_SIZE = 13  # points
COLUMN_JUMP = 40  # points; more than two lines back up the page


class IngestError(RuntimeError):
    """The PDF could not be turned into a trustworthy handbook."""


def _section_title(lines: list[dict]) -> str | None:
    """Join the large lines at the top of a page (some titles wrap onto two)."""
    title = [ln["text"].strip() for ln in lines if ln["chars"][0]["size"] >= SECTION_TITLE_MIN_SIZE]
    return " ".join(title) or None


def _headings(page: pdfplumber.page.Page) -> list[tuple[str, int, float]]:
    """Title, level and position of each heading. A title that wraps is joined up."""
    found: list[tuple[str, int, float]] = []
    previous_bottom = 0.0
    lines = [ln for ln in page.extract_text_lines() if not ln["text"].strip().isdigit()]
    for position, line in enumerate(lines):
        size = max(char["size"] for char in line["chars"])
        text = line["text"].strip().rstrip(":")
        # A few sections open a page with a bold line at body size instead of a large title.
        opens_page = position == 0 and all("Bold" in c["fontname"] for c in line["chars"])
        if (size < SUBSECTION_MIN_SIZE and not opens_page) or text.startswith("•"):
            continue
        level = 1 if size >= SECTION_TITLE_MIN_SIZE else 2
        wraps = found and found[-1][1] == level and line["top"] - previous_bottom < size * 0.5
        if wraps:
            title, _, top = found.pop()
            found.append((f"{title} {text}", level, top))
        else:
            found.append((text, level, line["top"] / float(page.height)))
        previous_bottom = line["bottom"]
    return found


def _page_text(page: pdfplumber.page.Page) -> str:
    """Read across the page, unless it has columns, which must be read one at a time.

    The PDF stores columns one after another, so reading in stored order jumps back up
    the page where a new column starts.
    """
    words = page.extract_words(use_text_flow=True)
    has_columns = any(
        before["top"] - after["top"] > COLUMN_JUMP and after["x0"] > page.width * 0.4
        for before, after in zip(words, words[1:], strict=False)
    )
    text = page.extract_text(use_text_flow=has_columns) or ""
    # Some list dashes sit on a line of their own and would split sentences.
    return "\n".join(line for line in text.splitlines() if line.strip() != "-")


def _strip_printed_number(text: str) -> tuple[int | None, str]:
    """The page number is a line of its own, first or last on the page."""
    lines = text.strip().splitlines()
    for index in (0, -1):
        if lines and re.fullmatch(r"\d{1,3}", lines[index].strip()):
            return int(lines.pop(index)), "\n".join(lines).strip()
    return None, "\n".join(lines).strip()


def _load_transcripts(path: Path, sha256: str) -> tuple[dict[int, list[str]], dict[int, list]]:
    """Text we typed out for pages that are pictures, and where each row is, by PDF page."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["handbook_sha256"] != sha256:
        log.warning("Chart transcripts belong to another edition and were ignored")
        return {}, {}
    texts = {int(page): lines for page, lines in data["pages"].items()}
    return texts, {int(page): _rows(chart) for page, chart in data.get("rows", {}).items()}


def _rows(chart: dict) -> list[ChartRow]:
    """Turn the ruled lines measured on a chart into one box for each age."""
    lines = chart["lines"]
    if len(lines) != len(chart["ages"]) + 1:
        raise IngestError("A chart needs one more line than it has ages. Check the transcripts.")
    return [
        ChartRow(age=age, left=chart["left"], width=chart["width"], top=top, height=foot - top)
        for age, top, foot in zip(chart["ages"], lines, lines[1:], strict=False)
    ]


def ingest(pdf_path: Path, transcripts_path: Path | None = None) -> Handbook:
    """Read the PDF into pages and sections, and stop if the result can't be trusted."""
    if not pdf_path.exists():
        raise IngestError(f"No PDF at {pdf_path}. See data/README.md for where to get it.")
    sha256 = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    transcripts, rows = {}, {}
    if transcripts_path:
        transcripts, rows = _load_transcripts(transcripts_path, sha256)

    pages: list[Page] = []
    sections: list[Section] = []
    section = "Cover"
    with pdfplumber.open(pdf_path) as pdf:
        title = (pdf.metadata or {}).get("Title") or pdf_path.stem
        for number, raw in enumerate(pdf.pages, start=1):
            printed, text = _strip_printed_number(_page_text(raw))
            section = _section_title(raw.extract_text_lines()) or section
            transcript = transcripts.get(number)
            if transcript:
                text = "\n".join(transcript)
            elif printed is not None and not text:
                raise IngestError(
                    f"Printed page {printed} is a picture with no transcript. "
                    f"Add it to {transcripts_path or 'a transcripts file'}."
                )
            if printed is not None:
                # A picture page has no headings to find, so its transcript's first line serves.
                headings = [(transcript[0], 2, 0.0)] if transcript else _headings(raw)
                sections += [
                    Section(title=t, level=lv, top=top, pdf_page=number, printed_page=printed)
                    for t, lv, top in headings
                ]
            pages.append(
                Page(
                    pdf_page=number,
                    printed_page=printed,
                    section=section,
                    text=text,
                    from_image=bool(transcript),
                    rows=rows.get(number, []),
                )
            )

    # Citations rely on printed page numbers, so check that none is missing.
    printed_numbers = [p.printed_page for p in pages if p.printed_page is not None]
    if not printed_numbers:
        raise IngestError("No printed page numbers found, so answers could not cite pages.")
    if printed_numbers != list(
        range(printed_numbers[0], printed_numbers[0] + len(printed_numbers))
    ):
        raise IngestError("Printed page numbers are not consecutive; check the PDF.")
    return Handbook(title=title, sha256=sha256, pages=pages, sections=sections)


def main() -> None:
    """Read the PDF and save the result, so later starts are quick."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = get_settings()
    source = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else None
    try:
        download.ensure(settings.handbook_pdf, settings.chart_transcripts, source)
    except download.DownloadError as error:
        raise SystemExit(str(error)) from error
    handbook = ingest(settings.handbook_pdf, settings.chart_transcripts)
    settings.handbook_json.write_text(handbook.model_dump_json(indent=1), encoding="utf-8")
    log.info("Wrote %d pages to %s", len(handbook.pages), settings.handbook_json)


if __name__ == "__main__":
    main()
