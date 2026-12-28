"""Reads one uploaded PDF, or draws its pages. A process of its own, started by reader.py.

The PDF comes from a stranger, and a tiny file can make the PDF library run for ever or fill the
memory. In here, that harms nothing else: reader.py stops this process when its time is up.

The PDF arrives on standard input and is never written to a file. The result leaves as JSON.
"""

import json
import re
import statistics
import sys
from collections.abc import Callable
from io import BytesIO

import pdfplumber
import pypdfium2
import pypdfium2.raw as pdfium
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfplumber.utils.exceptions import PdfminerException

from nora.documents.drawing import draw
from nora.documents.layout import jumbled
from nora.handbook.reading import page_text

MEMORY_BYTES = 1024 * 1024 * 1024
MIN_SIZE = 4  # points. Nobody can read smaller print, but it could hide orders to the model
HEADING_RATIO = 1.15  # how much larger than ordinary text a heading is
MAIN_RATIO = 1.5  # and the title of a main section
MAX_HEADING = 100  # characters
MAX_HEADINGS = 1500
FEW_LETTERS = 100  # a scanner may stamp its name or a page number on a scan
# A model reads about 4 English letters as one token, but far fewer of these. Measured with OpenAI's
# own counter: how many English letters each one counts for.
_DENSE = [
    (re.compile(r"[0-9!-/:-@\[-`{-~]"), 2.5),  # digits and signs, as in price tables
    (re.compile(r"[\u1100-\u11ff\u2e80-\ud7ff\uf900-\ufaff]"), 2.75),  # Chinese, Japanese, Korean
    (re.compile(r"[\u0080-\u10ff\u1200-\u2e7f]"), 1.4),  # accents, and all other alphabets
]
DRAW = "draw"  # the first word reader.py sends when it wants drawings and not text
CODES = "(cid:"  # how the library writes a letter it can't name


def is_pdf(data: bytes) -> bool:
    """Does this look like a PDF? Its mark may come a little after the start of the file."""
    return b"%PDF-" in data[:1024]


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


def is_turned(page: pdfplumber.page.Page) -> bool:
    """Do most words lie on their side or upside down? The library can't put those in order."""
    letters = [char for char in page.chars if char["text"].strip()]
    # The first number of a letter's matrix is above zero only if the letter runs left to right.
    # A slanted watermark still runs that way.
    return 2 * sum(char["matrix"][0] <= 0.01 for char in letters) > len(letters)


def is_scan(page: pdfplumber.page.Page, text: str) -> bool:
    """Are this page's words, if it has any, in a picture?"""
    letters = len(text.strip())
    if not letters:
        return bool(page.images or page.curves)  # curves can be letters drawn as shapes
    largest = max((i["width"] * i["height"] for i in page.images), default=0)
    return letters < FEW_LETTERS and largest > page.width * page.height / 2


def read(
    data: bytes,
    max_pages: int,
    max_characters: int,
    max_scans: int = 0,
    tell: Callable[[int, int], None] = lambda done, of: None,
) -> dict:
    """The words of each page and the headings, or the reason this PDF can't be used.

    `scans` holds a drawing of each page to read again, up to `max_scans`: the scanned ones, and
    then the most jumbled ones. `pictures` lists the scanned pages that are left, and `jumbled`
    every page whose words are right but out of order. `tell` hears how many pages are done.
    """
    if not is_pdf(data):
        return {"problem": "not_a_pdf"}
    texts: list[str] = []
    scanned: list[int] = []  # pages to read from a drawing, because the words can't be taken out
    mixed: dict[int, int] = {}  # how jumbled a page is
    lines: list[dict] = []
    sizes: list[float] = []
    total = 0
    with pdfplumber.open(BytesIO(data)) as pdf:
        if len(pdf.pages) > max_pages:
            return {"problem": "too_many_pages", "pages": len(pdf.pages)}
        for number, raw in enumerate(pdf.pages, start=1):
            tell(number - 1, len(pdf.pages))
            page = readable(raw)
            turned = is_turned(page)
            text = "" if turned else page_text(page)  # a drawing of a turned page can be read
            total += reading_size(text)
            if total > max_characters:
                return {"problem": "too_long"}
            if turned or is_scan(raw, text):
                scanned.append(number)
            elif broken := jumbled(page, text):
                mixed[number] = broken
            some, these = ([], []) if turned else large_lines(page, number)
            lines += some
            sizes += these
            texts.append(text)
            page.close()
            raw.close()  # or a long PDF would fill the memory
    whole = "".join(texts)
    chosen, pictures = scanned[:max_scans], scanned[max_scans:]
    if len(pictures) > len(texts) / 2:
        return {"problem": "too_many_scans", "pages": len(scanned)}
    if not whole.strip() and not chosen:
        return {"problem": "no_words"}
    if whole.count(CODES) * 20 > len(whole) or whole.count("\ufffd") * 10 > len(whole):
        return {"problem": "garbled"}
    found = headings([line for line in lines if line["page"] not in chosen], sizes)
    worst = sorted(mixed, key=mixed.get, reverse=True)[: max(0, max_scans - len(chosen))]
    return {
        "pages": texts,
        "pictures": pictures,
        "headings": found,
        "scans": drawn(data, sorted([*chosen, *worst])),
        "jumbled": list(mixed),
    }


def drawn(data: bytes, chosen: list[int]) -> dict[int, str]:
    """A drawing of each scanned page, by its number."""
    if not chosen:
        return {}  # so most PDFs never reach the library that draws
    pdf = pypdfium2.PdfDocument(data)
    try:
        return {number: draw(pdf, number) for number in chosen}
    finally:
        pdf.close()


def draw_all(
    data: bytes, max_pages: int, tell: Callable[[int, int], None] = lambda done, of: None
) -> dict:
    """A drawing of every page, for a letter, or the reason this PDF can't be used.

    A letter is looked at and never searched, so its text isn't taken out at all.
    """
    if not is_pdf(data):
        return {"problem": "not_a_pdf"}
    try:
        pdf = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as error:
        locked = error.err_code == pdfium.FPDF_ERR_PASSWORD
        return {"problem": "locked" if locked else "damaged"}
    try:
        count = len(pdf)
        if count > max_pages:
            return {"problem": "too_many_pages", "pages": count}
        drawings = []
        for number in range(1, count + 1):
            tell(number - 1, count)
            drawings.append(draw(pdf, number))
        return {"drawings": drawings}
    finally:
        pdf.close()


def main() -> None:
    """Read from standard input. Each line of standard output is JSON, the result last."""
    limit_memory()
    # Nothing the library prints may end up in the answer.
    answer, sys.stdout = sys.stdout, sys.stderr

    def tell(done: int, of: int) -> None:
        """Send word of a finished page, which also shows that this process isn't stuck."""
        print(json.dumps({"done": done, "of": of}), file=answer, flush=True)

    try:
        data = sys.stdin.buffer.read()
        if sys.argv[1] == DRAW:
            result = draw_all(data, int(sys.argv[2]), tell)
        else:
            result = read(data, *map(int, sys.argv[1:4]), tell)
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
