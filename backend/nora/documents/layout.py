"""Finds pages whose words come out jumbled: tables without lines, and columns stored out of order.

Reading straight across such a page mixes the lines of one cell or column with those of the next.
The words are right and their order is wrong, so a page like this is read again from a drawing.
"""

import difflib
import re
from collections import Counter

import pdfplumber

from nora.handbook.models import ScanLine, normalize

GAP = 1.0  # times the size of the print. A wider space than this parts two columns
LINE = 1.7  # times the size of the print. Lines further apart than this don't belong together
MAX_FIXES = 3  # misread words on one page that are put right
BROKEN = 2  # how many jumbled places make a page worth reading again. One could be chance
MAX_WORDS = 3000  # a page with more is not read again, because the model would take too long
# A whole number with its points and commas, a word, or a sign that changes what a number means.
_WORD = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+|[$€£%<>]")


def _segments(page: pdfplumber.page.Page) -> list[list[dict]]:
    """Each printed line of the page as its parts, with wide spaces between them."""
    lines: list[list[dict]] = []
    words = page.extract_words(extra_attrs=["size"])
    for word in sorted(words, key=lambda w: (round(w["bottom"]), w["x0"])):
        if lines and abs(lines[-1][-1]["bottom"] - word["bottom"]) < word["size"] * 0.3:
            before = lines[-1][-1]
            if word["x0"] - before["x1"] <= word["size"] * GAP:
                before["words"].append(word["text"])
                before["x1"] = word["x1"]
                continue
        else:
            lines.append([])
        lines[-1].append({**{k: word[k] for k in ("x0", "x1", "bottom", "size")}})
        lines[-1][-1]["words"] = [word["text"]]
    return lines


def _squeezed(words: list[str]) -> str:
    """Words without the spaces between them, which differ from one way of reading to another."""
    return "".join("".join(words).split())


def jumbled(page: pdfplumber.page.Page, text: str) -> int:
    """How many sentences `text` breaks that go on in the line below, inside a cell or column.

    0 means the page reads well enough.
    """
    lines = _segments(page)
    if sum(len(part["words"]) for line in lines for part in line) > MAX_WORDS:
        return 0
    whole, broken = _squeezed([text]), 0
    for number, line in enumerate(lines):
        if len(line) < 2 and (number + 1 == len(lines) or len(lines[number + 1]) < 2):
            continue  # nothing stands beside these two lines
        for part in line:
            below = _below(part, lines[number + 1 :])
            if not below or not _goes_on(part["words"], below["words"][0]):
                continue
            if _squeezed([*part["words"][-2:], *below["words"][:2]]) not in whole:
                broken += 1
    return broken if broken >= BROKEN else 0


def _goes_on(words: list[str], after: str) -> bool:
    """Is this one sentence over two lines? Prices or dates under each other are not."""
    if words[-1][-1] in ".!?:;":
        return False
    return after[0].islower() or (after[0].isdigit() and len(words) > 2)


def _below(part: dict, lines: list[list[dict]]) -> dict | None:
    """The words that start right under these, on the next line of the same cell or column."""
    for line in lines:
        if line[0]["bottom"] - part["bottom"] > part["size"] * LINE:
            return None
        for other in line:
            if abs(other["x0"] - part["x0"]) < 2 and other["bottom"] > part["bottom"] + 1:
                return other
    return None


def _words(text: str) -> Counter:
    """How often each word, number and money sign is on a page, wherever it stands."""
    return Counter(_WORD.findall(normalize(text)))


def confirmed(lines: list[ScanLine], text: str) -> list[ScanLine] | None:
    """A model's reading of a jumbled page, if it holds just the words that the PDF itself holds.

    `text` has the right words in the wrong order, so together they give both. A single misread
    word is put right from the PDF. With anything more than that, the reading can't be trusted.
    """
    theirs, ours = _words("\n".join(line.text for line in lines)), _words(text)
    added, missing = theirs - ours, ours - theirs
    for word in list(added):  # a word parted at the end of a line, which the model put together
        halves = next(((a, b) for a in missing for b in missing if a + b == word), None)
        if halves:
            added -= Counter([word])
            missing -= Counter(halves)
    if not added and not missing:
        return lines
    if len(added) > MAX_FIXES or sum(added.values()) != sum(missing.values()):
        return None
    fixed = [line.model_copy() for line in lines]
    for word, count in added.items():
        near = difflib.get_close_matches(word, missing, n=1, cutoff=0.7)
        # If the wrong word also stands elsewhere on the page, nothing tells the two apart.
        if not near or missing[near[0]] != count or word in ours:
            return None
        spot = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.IGNORECASE)
        for line in fixed:
            line.text = spot.sub(lambda _, right=near[0]: right, line.text)
        del missing[near[0]]
    # Looked at again as a whole, so a fix that went wrong is never used.
    return fixed if _words("\n".join(line.text for line in fixed)) == ours else None
