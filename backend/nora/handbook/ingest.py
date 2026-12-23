"""Turn the handbook PDF into structured pages. Run: python -m nora.handbook.ingest"""

import hashlib
import json
import logging
import re
from pathlib import Path

import pdfplumber

from nora.config import get_settings
from nora.handbook.models import Handbook, Page

log = logging.getLogger(__name__)

SECTION_TITLE_MIN_SIZE = 18  # points; section titles are 22 pt, body text is 12 pt
COLUMN_JUMP = 40  # points; more than two lines back up the page


class IngestError(RuntimeError):
    """The PDF could not be turned into a trustworthy handbook."""


def _section_title(lines: list[dict]) -> str | None:
    """Join the large lines at the top of a page (some titles wrap onto two)."""
    title = [ln["text"].strip() for ln in lines if ln["chars"][0]["size"] >= SECTION_TITLE_MIN_SIZE]
    return " ".join(title) or None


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


def _load_transcripts(path: Path, sha256: str) -> dict[int, list[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["handbook_sha256"] != sha256:
        log.warning("Chart transcripts belong to another edition and were ignored")
        return {}
    return {int(page): lines for page, lines in data["pages"].items()}


def ingest(pdf_path: Path, transcripts_path: Path | None = None) -> Handbook:
    if not pdf_path.exists():
        raise IngestError(f"No PDF at {pdf_path}. See data/README.md for where to get it.")
    sha256 = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    transcripts = _load_transcripts(transcripts_path, sha256) if transcripts_path else {}

    pages: list[Page] = []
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
            pages.append(
                Page(
                    pdf_page=number,
                    printed_page=printed,
                    section=section,
                    text=text,
                    from_image=bool(transcript),
                )
            )

    printed_numbers = [p.printed_page for p in pages if p.printed_page is not None]
    if not printed_numbers:
        raise IngestError("No printed page numbers found, so answers could not cite pages.")
    if printed_numbers != list(
        range(printed_numbers[0], printed_numbers[0] + len(printed_numbers))
    ):
        raise IngestError("Printed page numbers are not consecutive; check the PDF.")
    return Handbook(title=title, sha256=sha256, pages=pages)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = get_settings()
    handbook = ingest(settings.handbook_pdf, settings.chart_transcripts)
    settings.handbook_json.write_text(handbook.model_dump_json(indent=1), encoding="utf-8")
    log.info("Wrote %d pages to %s", len(handbook.pages), settings.handbook_json)


if __name__ == "__main__":
    main()
