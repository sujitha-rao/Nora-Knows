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


class Page(BaseModel):
    pdf_page: int
    printed_page: int | None
    section: str
    text: str
    from_image: bool = False

    @cached_property
    def normalized(self) -> str:
        return normalize(self.text)


class Handbook(BaseModel):
    title: str
    sha256: str
    pages: list[Page]

    @classmethod
    def load(cls, path: Path) -> "Handbook":
        return cls.model_validate_json(path.read_text(encoding="utf-8"))

    @cached_property
    def by_printed_page(self) -> dict[int, Page]:
        return {p.printed_page: p for p in self.pages if p.printed_page is not None}

    @cached_property
    def normalized(self) -> str:
        return " ".join(p.normalized for p in self.pages)

    def find_quote(self, quote: str, near: int) -> Page | None:
        """Return the page holding `quote`, trying the page the model named first."""
        needle = normalize(quote).strip(" .…\"'")
        if len(needle) < 8:
            return None
        ordered = sorted(self.by_printed_page.values(), key=lambda p: abs(p.printed_page - near))
        return next((p for p in ordered if needle in p.normalized), None)

    def as_prompt(self) -> str:
        """The whole handbook, one tagged block per printed page."""
        return "\n\n".join(
            f'<page number="{p.printed_page}" section="{p.section}">\n{p.text}\n</page>'
            for p in self.pages
            if p.printed_page is not None
        )
