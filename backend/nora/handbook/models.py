"""The structured handbook."""

import re
import unicodedata
from functools import cached_property
from pathlib import Path

from pydantic import BaseModel

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—−"), "-")
_QUOTES = {ord("’"): "'", ord("‘"): "'", ord("“"): '"', ord("”"): '"'}


def normalize(text: str) -> str:
    """Fold case, spacing, bullets, curly quotes and line-break hyphens for matching."""
    text = unicodedata.normalize("NFKC", text).translate(_DASHES).translate(_QUOTES)
    text = re.sub(r"[•●®™]", " ", text)
    text = re.sub(r"-\s+", "-", text)
    return re.sub(r"\s+", " ", text).strip().lower()


class Box(BaseModel):
    """A part of a page. Positions are percentages of the page."""

    left: float
    top: float
    width: float
    height: float


class ChartRow(Box):
    """One row of a chart that is a picture."""

    age: int  # in the chart's own unit, months or years


class Picture(Box):
    """A picture a member can enlarge and ask about."""

    title: str
    note: str = ""  # our own remark. Kept apart, so it can never be quoted as the handbook's words
    lines: list[str] = []  # the words in it, unless they are already the text of the page

    def as_box(self) -> Box:
        """Only where it is."""
        return Box(left=self.left, top=self.top, width=self.width, height=self.height)


class ScanLine(Box):
    """A line of print on a scanned page, as a model read it."""

    text: str
    heading: bool = False


class Page(BaseModel):
    """The text of one page and the section it belongs to."""

    pdf_page: int
    printed_page: int | None
    section: str
    text: str
    from_image: bool = False  # the text comes from our transcript of a picture
    rows: list[ChartRow] = []  # only for charts
    pictures: list[Picture] = []
    scan: list[ScanLine] = []  # only for the scanned pages of an upload

    @cached_property
    def normalized(self) -> str:
        """The text and the words in its pictures, ready to compare with a quote."""
        return normalize("\n".join([self.text, *(ln for p in self.pictures for ln in p.lines)]))

    def picture_with(self, quote: str) -> Picture | None:
        """The picture a quote comes from, or None when the page prints those words itself."""
        needle = normalize(quote).strip(" .…\"'")
        if needle in normalize(self.text):
            return None
        return next((p for p in self.pictures if needle in normalize("\n".join(p.lines))), None)

    def boxes_of(self, quote: str) -> list[Box]:
        """Where a quote is on a scanned page: the lines that hold any part of it."""
        needle = "".join(normalize(quote).strip(" .…\"'").split())
        whole, ends = "", []
        for line in self.scan:
            whole += "".join(normalize(line.text).split())
            ends.append(len(whole))
        start = whole.find(needle) if needle else -1
        if start < 0:
            return []
        starts = [0, *ends[:-1]]
        return [
            Box(left=line.left, top=line.top, width=line.width, height=line.height)
            for line, first, last in zip(self.scan, starts, ends, strict=True)
            if first < start + len(needle) and start < last
        ]

    def as_prompt(self) -> str:
        """The page as the model reads it. The covers are page 0."""
        pictures = "".join(
            f'\n<picture title="{p.title}" note="{p.note}">\n{"\n".join(p.lines)}\n</picture>'
            for p in self.pictures
            if p.lines
        )
        return (
            f'<page number="{self.printed_page or 0}" section="{self.section}">\n'
            f"{self.text}{pictures}\n</page>"
        )


class Section(BaseModel):
    """An entry in the clickable list of sections."""

    title: str
    level: int  # 1 for a main section, 2 for a part of one
    pdf_page: int
    printed_page: int
    top: float  # how far down the page the heading sits, from 0 to 1


FORMAT = 5  # raise this when the shape or the reading changes, so old files are rebuilt


class Handbook(BaseModel):
    """Every page and section, plus the fingerprint of the PDF they came from."""

    format: int = FORMAT
    sections: list[Section] = []
    title: str
    sha256: str
    pages: list[Page]

    @classmethod
    def load(cls, path: Path) -> "Handbook":
        """Read a saved handbook."""
        return cls.model_validate_json(path.read_text(encoding="utf-8"))

    @cached_property
    def by_printed_page(self) -> dict[int, Page]:
        """Pages by the number printed on them."""
        return {p.printed_page: p for p in self.pages if p.printed_page is not None}

    @cached_property
    def normalized(self) -> str:
        """The whole text, ready to compare with a phone number or amount."""
        return " ".join(p.normalized for p in self.pages)

    def find_quote(self, quote: str, near: int) -> Page | None:
        """Return the page holding `quote`, trying the page the model named first."""
        needle = normalize(quote).strip(" .…\"'")
        # A few letters could match anywhere, so they prove nothing.
        if len(needle) < 8:
            return None
        # The covers have no printed number, so they count as page 0.
        ordered = sorted(self.pages, key=lambda p: abs((p.printed_page or 0) - near))
        return next((p for p in ordered if needle in p.normalized), None)

    def as_prompt(self) -> str:
        """The whole handbook, one tagged block per page."""
        return "\n\n".join(p.as_prompt() for p in self.pages)
