"""Finish a quote the model cut short, using the handbook's own words.

The page highlights exactly what a quote holds, so half a sentence is half a highlight.
"""

import re

from nora.handbook.models import Page, normalize

MAX_QUOTE_WORDS = 45
_EDGES = " .…\"'"
_BULLETS = "•●"
# A full stop after one of these doesn't end a sentence.
_TITLES = {"dr", "mr", "mrs", "ms", "st", "no", "vs", "e.g", "i.e", "etc", "w", "e", "n", "s"}
_END = re.compile(r"[.?!][\"'”’)\]]*(?=\s|$)")
_CLAUSE = re.compile(r"[,;](?=\s)")
_ITEM = re.compile(rf"\s*(?:[{_BULLETS}]|\(?\d{{1,2}}[).]\s|\n)")


def _with_positions(text: str) -> tuple[str, list[int]]:
    """The text as `normalize` writes it, and where each letter of that came from."""
    letters: list[str] = []
    places: list[int] = []
    for place, original in enumerate(text):
        # A space at each side, because `normalize` trims the ends.
        plain = normalize(f"x{original}x")[1:-1] if not original.isspace() else " "
        for letter in plain:
            if letter == " " and (not letters or letters[-1] in " -"):
                continue
            letters.append(letter)
            places.append(place)
    return "".join(letters), places


def _is_abbreviation(before: str, after: str) -> bool:
    """Is the full stop between these part of a short form, such as "Dr." or "5 p.m. or later"?"""
    word = re.split(r"[\s(]", before)[-1].lower()
    if word in _TITLES:
        return True
    following = after.lstrip()[:1]
    return "." in word and "@" not in word and (following.islower() or following.isdigit())


def _hard_break(lines: list[str], at: int) -> bool:
    """Does a line stop well short of the edge? Then it is a table row, an address or a heading."""
    width = max(map(len, lines))
    first_word = (lines[at + 1].split() or [""])[0]
    return len(lines[at]) + 1 + len(first_word) < width * 0.8


def _sentence_end(text: str, start: int) -> int | None:
    """Where the sentence or list item that `start` is in ends. None if it runs off the page."""
    lines = text.split("\n")
    at = start
    while at < len(text):
        if (stop := _END.match(text, at)) and not (
            text[at] == "." and _is_abbreviation(text[:at], text[stop.end() :])
        ):
            return stop.end()
        if text[at] in _BULLETS:
            return at
        if text[at] == "\n":
            line = text.count("\n", 0, at)
            if _ITEM.match(text, at + 1) or _hard_break(lines, line):
                return at
        at += 1
    return None


def complete(quote: str, page: Page, others: list[str]) -> str:
    """The quote, carried on to the end of its sentence if it stopped before it.

    It is left alone in a chart, when the sentence runs onto the next page, and when the rest holds
    another quote of the same answer, because each highlight should mark its own words. When the
    whole sentence is too long, it goes on only to the next comma.
    """
    if page.from_image:
        return quote
    needle = normalize(quote).strip(_EDGES)
    letters, places = _with_positions(page.text)
    found = letters.find(needle)
    if not needle or found < 0:
        return quote
    last = found + len(needle)
    start = places[last - 1] + 1
    end = _sentence_end(page.text, start)
    if end is None or not re.search(r"\w", page.text[start:end]):
        return quote  # already whole
    added = page.text[start:end]
    in_list = page.text.rfind("\n", 0, start) + 1
    if "\n" in added and added[-1] not in ".?!:;)" and page.text[in_list] not in _BULLETS:
        return quote  # the next line is a heading or a slogan, not more of the same sentence
    if len(quote.split()) + len(added.split()) > MAX_QUOTE_WORDS:
        comma = _CLAUSE.search(added)
        if comma is None or not re.search(r"\w", added[: comma.start()]):
            return quote
        added = added[: comma.start()]
        if len(quote.split()) + len(added.split()) > MAX_QUOTE_WORDS:
            return quote
    for other in others:
        at = letters.find(normalize(other).strip(_EDGES))
        if at >= 0 and places[at] >= start and places[at] < start + len(added):
            return quote
    # Lines are joined as they would be read, and a word split by a hyphen is put back together.
    added = re.sub(r"\s+", " ", re.sub(r"-\s*\n\s*", "-", added))
    return quote.rstrip(" .…\"'\n") + added.rstrip()
