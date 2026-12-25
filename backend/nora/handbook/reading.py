"""Read the words of one PDF page in the order a person would. Used for the handbook and uploads."""

import re

import pdfplumber
from pdfplumber.table import Table

MAX_CELL_WORDS = 25  # a longer cell holds prose, not a table entry
COLUMN_JUMP = 40  # points; more than two lines back up the page


def _is_bold(page: pdfplumber.page.Page, cell: tuple | None) -> bool:
    """Is everything in this table cell bold, as in a heading?"""
    chars = page.crop(cell).chars if cell else []
    return bool(chars) and all("Bold" in char["fontname"] for char in chars)


def _table_text(page: pdfplumber.page.Page, table: Table) -> str | None:
    """A ruled table in the order a person reads it, or None if plain reading does as well.

    Most tables are read row by row. A table with another bold heading lower down is really
    several lists side by side, so there each column is read to its end.
    """
    rows = [[(cell or "").strip() for cell in row] for row in table.extract()]
    if len(rows) < 2 or max(map(len, rows)) < 2:
        return None
    if any(len(cell.split()) > MAX_CELL_WORDS for row in rows for cell in row):
        return None  # columns of prose, which _read handles
    if any(_is_bold(page, cell) for row in table.rows[1:] for cell in row.cells):
        return "\n".join(cell for column in zip(*rows, strict=True) for cell in column if cell)
    lines: list[str] = []
    for row in rows:
        cells = [cell.split("\n") for cell in row if cell]
        if len({len(cell) for cell in cells}) == 1:
            lines += [" ".join(parts) for parts in zip(*cells, strict=True)]
        else:  # one label beside several lines
            lines += " ".join("\n".join(cell) for cell in cells).split("\n")
    return "\n".join(lines)


def page_text(page: pdfplumber.page.Page) -> str:
    """The words of a page in reading order, with each ruled table read as a table."""
    parts: list[str] = []
    top = 0.0
    for table in sorted(page.find_tables(), key=lambda t: t.bbox[1]):
        text = _table_text(page, table)
        if text is None or table.bbox[1] < top:
            continue
        parts += [_read(page.crop((0, top, page.width, table.bbox[1]))), text]
        top = table.bbox[3]
    if not parts:
        return _read(page)
    # The PDF stores the page number before the rest, so it may come first in the last part.
    number, rest = strip_printed_number(_read(page.crop((0, top, page.width, page.height))))
    parts += [rest, str(number) if number is not None else ""]
    return "\n".join(part for part in parts if part)


def _read(page: pdfplumber.page.Page) -> str:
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


def strip_printed_number(text: str) -> tuple[int | None, str]:
    """The page number is a line of its own, first or last on the page."""
    lines = text.strip().splitlines()
    for index in (0, -1):
        if lines and re.fullmatch(r"\d{1,3}", lines[index].strip()):
            return int(lines.pop(index)), "\n".join(lines).strip()
    return None, "\n".join(lines).strip()
