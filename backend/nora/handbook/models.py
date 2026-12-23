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


class ChartRow(BaseModel):
    """One row of a chart that is a picture. Positions are percentages of the page."""

    age: int  # in the chart's own unit, months or years
    left: float
    top: float
    width: float
    height: float


class Page(BaseModel):
    """The text of one page and the section it belongs to."""

    pdf_page: int
    printed_page: int | None
    section: str
    text: str
    from_image: bool = False  # the text comes from our transcript of a picture
    rows: list[ChartRow] = []  # only for charts

    @cached_property
    def normalized(self) -> str:
        """The text, ready to compare with a quote."""
        return normalize(self.text)


class Section(BaseModel):
    """An entry in the clickable list of sections."""

    title: str
    level: int  # 1 for a main section, 2 for a part of one
    pdf_page: int
    printed_page: int
    top: float  # how far down the page the heading sits, from 0 to 1


FORMAT = 3  # raise this when the saved shape changes, so old files are rebuilt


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
        """The whole handbook, one tagged block per page. The covers are page 0."""
        return "\n\n".join(
            f'<page number="{p.printed_page or 0}" section="{p.section}">\n{p.text}\n</page>'
            for p in self.pages
        )
