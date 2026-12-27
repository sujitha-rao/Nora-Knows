"""Finds the pages of a very long PDF that a question is about.

A PDF that fits is read whole, and never comes here. For a longer one, each page is ranked in two
ways: by the words it shares with the question, and by how close its meaning is, which also works
across languages. The lists of page numbers live in memory with the PDF's words, and go with them.
"""

import asyncio
import logging
import math
import re
from array import array
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from openai import AsyncOpenAI

from nora.config import Settings
from nora.handbook.models import Handbook, Page, normalize
from nora.openai_client import AssistantError, embed
from nora.tracing import private, step

log = logging.getLogger(__name__)

PIECE = 1200  # letters. A short piece has one subject, so its meaning is easier to compare
OVERLAP = 200  # letters at the end of a piece that start the next one too
AT_A_TIME = 128  # pieces in one request
AT_ONCE = 4  # requests at the same time, for one PDF
NUMBERS = 512  # that describe the meaning of a piece. More didn't find more pages
SOFTEN = 20  # keeps the first place of one list from outweighing good places in both
OPENING = 2  # pages at the front are always read, because they say what the PDF is
BESIDE = 3  # how many of the best pages bring the page before and after with them
_WORD = re.compile(r"\w+")


@dataclass
class Index:
    """What is needed to search one PDF."""

    words: list[Counter]  # for each page
    rarity: dict[str, float]  # a word on few pages says more than one on every page
    usual: float  # how many words a page has on average
    pieces: list[tuple[int, array]]  # the place of a page in the list, and the meaning of a piece


def _words(text: str) -> list[str]:
    """The words to compare, each cut to its start, so "cancelled" also finds "cancellation"."""
    return [word if word.isdigit() else word[:6] for word in _WORD.findall(normalize(text))]


def _pieces(page: Page) -> list[str]:
    """A page in short pieces, each under the title of its section."""
    starts = range(0, max(1, len(page.text) - OVERLAP), PIECE - OVERLAP)
    return [f"{page.section}\n{page.text[start : start + PIECE]}" for start in starts]


class PageSearch:
    """Prepares a long PDF once, and then ranks its pages for each question."""

    def __init__(self, client: AsyncOpenAI, settings: Settings, budget):
        """`budget` is the part of the daily limit that uploads may use."""
        self._client = client
        self._settings = settings
        self._budget = budget

    async def index(
        self, pages: Handbook, tell: Callable[[int, int], None] = lambda done, of: None
    ) -> Index:
        """Get a PDF ready. If its meaning can't be worked out, the search goes by words alone."""
        words = [Counter(_words(page.text)) for page in pages.pages]
        on = Counter(word for page in words for word in page)
        rarity = {
            word: math.log(1 + (len(words) - pages_with + 0.5) / (pages_with + 0.5))
            for word, pages_with in on.items()
        }
        usual = sum(page.total() for page in words) / max(1, len(words)) or 1
        texts = [
            (place, piece)
            for place, page in enumerate(pages.pages)
            if page.text.strip()
            for piece in _pieces(page)
        ]
        meanings = await self._meanings([piece for _, piece in texts], tell)
        found = [(place, one) for (place, _), one in zip(texts, meanings, strict=False)]
        log.info("document_indexed pages=%d by_meaning=%s", len(words), bool(found))
        return Index(words, rarity, usual, found)

    async def _meanings(self, texts: list[str], tell: Callable[[int, int], None]) -> list[array]:
        """The meaning of each text as numbers, or nothing at all if any can't be had."""
        gate, done = asyncio.Semaphore(AT_ONCE), 0
        batches = [texts[n : n + AT_A_TIME] for n in range(0, len(texts), AT_A_TIME)]

        async def one(batch: list[str]) -> list[array]:
            """Ask about some of them."""
            nonlocal done
            async with gate:
                found = await embed(self._client, self._settings, self._budget, batch, NUMBERS)
            done += 1
            tell(done, len(batches))
            return found

        tell(done, len(batches))
        tasks = []
        try:
            with private(), step("Compare meanings", "CHAIN"):
                async with asyncio.TaskGroup() as group:
                    tasks = [group.create_task(one(batch)) for batch in batches]
        except* AssistantError:
            log.warning("search_by_words_only")
            tasks = []
        return [meaning for task in tasks for meaning in task.result()]

    async def rank(self, index: Index, questions: list[str]) -> list[int]:
        """The places of all pages, the likeliest first.

        Give the question first. Others, such as the one before it, count too but for less.
        """
        meanings = await self._meanings(questions, lambda done, of: None) if index.pieces else []
        lists = []
        for number, question in enumerate(questions):
            weight = 1 / (number + 1)
            lists.append((weight, self._by_words(index, question)))
            if meanings:
                lists.append((weight, self._by_meaning(index, meanings[number])))
        points: Counter = Counter()
        for weight, order in lists:
            for rank, place in enumerate(order):
                points[place] += weight / (SOFTEN + rank)
        rest = [place for place in range(len(index.words)) if place not in points]
        return [place for place, _ in points.most_common()] + rest

    @staticmethod
    def _by_words(index: Index, question: str) -> list[int]:
        """Pages that share words with the question, by the usual formula for this (BM25)."""
        scores: Counter = Counter()
        for word in set(_words(question)):
            for place, words in enumerate(index.words):
                if times := words.get(word):
                    long = 0.25 + 0.75 * words.total() / index.usual
                    scores[place] += index.rarity[word] * times * 2.2 / (times + 1.2 * long)
        return [place for place, _ in scores.most_common()]

    @staticmethod
    def _by_meaning(index: Index, question: array) -> list[int]:
        """Pages by their piece that is closest in meaning to the question."""
        best: dict[int, float] = {}
        for place, piece in index.pieces:
            best[place] = max(best.get(place, -1.0), math.sumprod(piece, question))
        return sorted(best, key=best.get, reverse=True)


def fill(ranked: list[int], sizes: list[int], room: int, front: bool = True) -> list[int]:
    """The places to read, in the PDF's own order: the likeliest pages that fit in `room`.

    `front` adds the first pages, which say what the PDF is, and the neighbours of the best ones,
    because a table or a sentence can run on.
    """
    best = ranked[:BESIDE] if front else []
    beside = [near for place in best for near in (place, place + 1, place - 1)]
    opening = range(OPENING) if front else ()
    chosen: set[int] = set()
    for place in [*ranked[:1], *opening, *beside, *ranked]:
        if place in chosen or not 0 <= place < len(sizes):
            continue
        if sizes[place] > room:
            if place == ranked[0]:  # one enormous page is still better than none
                chosen.add(place)
                break
            continue
        chosen.add(place)
        room -= sizes[place]
    return sorted(chosen)
