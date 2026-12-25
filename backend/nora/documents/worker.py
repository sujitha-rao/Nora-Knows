"""Reads one uploaded PDF. This runs in a process of its own, started by reader.py.

The PDF comes from a stranger, and a tiny file can make the PDF library run for ever or fill the
memory. In here, that harms nothing else: reader.py stops this process when its time is up.

The PDF arrives on standard input and is never written to a file. The result leaves as JSON.
"""

import json
import re
import statistics
import sys
from io import BytesIO

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfplumber.utils.exceptions import PdfminerException

from nora.handbook.reading import page_text

MEMORY_BYTES = 1024 * 1024 * 1024
MIN_SIZE = 4  # points. Nobody can read smaller print, but it could hide orders to the model
HEADING_RATIO = 1.15  # how much larger than ordinary text a heading is
MAIN_RATIO = 1.5  # and the title of a main section
MAX_HEADING = 100  # characters
MAX_HEADINGS = 300
# A model reads about 4 English letters as one token, but far fewer of these. Measured with OpenAI's
# own counter: how many English letters each one counts for.
_DENSE = [
    (re.compile(r"[0-9!-/:-@\[-`{-~]"), 2.5),  # digits and signs, as in price tables
    (re.compile(r"[\u1100-\u11ff\u2e80-\ud7ff\uf900-\ufaff]"), 2.75),  # Chinese, Japanese, Korean
    (re.compile(r"[\u0080-\u10ff\u1200-\u2e7f]"), 1.4),  # accents, and all other alphabets
]
CODES = "(cid:"  # how the library writes a letter it can't name


def reading_size(text: str) -> int:
    """How much the model has to read, counted in English letters."""
    extra = sum(len(kind.findall(text)) * (weight - 1) for kind, weight in _DENSE)
    return round(len(text) + extra)


def limit_memory(limit: int = MEMORY_BYTES) -> None:
    """Stop this process from taking all the memory. macOS ignores this, and Linux keeps to it."""
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    except (ImportError, ValueError, OSError):
        return  # the time limit still holds


def readable(page: pdfplumber.page.Page) -> pdfplumber.page.Page:
    """The page without print that is too small to see or lies outside the paper."""
    left, top, right, bottom = page.bbox

    def keep(item: dict) -> bool:
        """Can a person see this letter? Lines and boxes always stay, for reading tables."""
        if item["object_type"] != "char":
            return True
        inside = left <= item["x0"] < right and top <= item["top"] < bottom
        return inside and item["size"] >= MIN_SIZE

    return page.filter(keep)


def large_lines(page: pdfplumber.page.Page, number: int) -> tuple[list[dict], list[float]]:
    """Lines that might be headings, and the size of every line."""
    found, sizes = [], []
    for line in page.extract_text_lines():
        size = max(char["size"] for char in line["chars"])
        text = " ".join(line["text"].split()).rstrip(":")
        sizes.append(size)
        if 2 < len(text) <= MAX_HEADING and any(c.isalpha() for c in text):
            top = min(1.0, max(0.0, line["top"] / float(page.height)))
            found.append({"title": text, "size": size, "page": number, "top": top})
    return found, sizes


def headings(lines: list[dict], sizes: list[float]) -> list[dict]:
    """The lines set larger than most of the text. Two of the same size in a row are one title."""
    usual = statistics.median(sizes) if sizes else 0
    found: list[dict] = []
    for line in lines:
        if line["size"] < usual * HEADING_RATIO:
            continue
        level = 1 if line["size"] >= usual * MAIN_RATIO else 2
        found.append({**{k: line[k] for k in ("title", "page", "top")}, "level": level})
    return found[:MAX_HEADINGS]


def read(data: bytes, max_pages: int, max_characters: int) -> dict:
    """The words of each page and the headings, or the reason this PDF can't be used."""
    if b"%PDF-" not in data[:1024]:
        return {"problem": "not_a_pdf"}
    texts: list[str] = []
    pictures: list[int] = []  # pages with a picture and no words
    lines: list[dict] = []
    sizes: list[float] = []
    total = 0
    with pdfplumber.open(BytesIO(data)) as pdf:
        if len(pdf.pages) > max_pages:
            return {"problem": "too_many_pages", "pages": len(pdf.pages)}
        for number, raw in enumerate(pdf.pages, start=1):
            page = readable(raw)
            text = page_text(page)
            total += reading_size(text)
            if total > max_characters:
                return {"problem": "too_long"}
            if not text.strip() and (raw.images or raw.curves):
                pictures.append(number)
            some, these = large_lines(page, number)
            lines += some
            sizes += these
            texts.append(text)
            page.close()
            raw.close()  # or a long PDF would fill the memory
    whole = "".join(texts)
    if not whole.strip() or len(pictures) > len(texts) / 2:
        return {"problem": "scanned"}
    if whole.count(CODES) * 20 > len(whole) or whole.count("\ufffd") * 10 > len(whole):
        return {"problem": "garbled"}
    return {"pages": texts, "pictures": pictures, "headings": headings(lines, sizes)}


def main() -> None:
    """Read from standard input, and answer on standard output."""
    limit_memory()
    # Nothing the library prints may end up in the answer.
    answer, sys.stdout = sys.stdout, sys.stderr
    try:
        result = read(sys.stdin.buffer.read(), int(sys.argv[1]), int(sys.argv[2]))
    except MemoryError:
        result = {"problem": "too_slow"}
    except PdfminerException as error:
        locked = any(isinstance(e, PDFPasswordIncorrect) for e in (*error.args, error.__cause__))
        result = {"problem": "locked" if locked else "damaged"}
    except Exception:  # a broken PDF can fail in countless ways, and all of them mean the same
        result = {"problem": "damaged"}
    json.dump(result, answer)


if __name__ == "__main__":
    main()
