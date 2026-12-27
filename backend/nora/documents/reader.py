"""Turns an uploaded PDF into pages that can be searched and quoted, without trusting the file."""

import asyncio
import hashlib
import json
import logging
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from nora.documents.layout import confirmed
from nora.documents.limits import BUSY, NO_KEY, Limits, Refused
from nora.documents.scans import ScanReader
from nora.documents.worker import DRAW, reading_size
from nora.handbook.models import Handbook, Page, ScanLine, Section
from nora.openai_client import AssistantError

log = logging.getLogger(__name__)

AT_ONCE = 2  # PDFs being read at the same time
WAIT_S = 40  # how long another one waits for its turn. A very long PDF takes about 30
LONGEST_LINE = 2**28  # bytes. The result is one line, with every drawing in it
_BACKEND = Path(__file__).resolve().parents[2]
# "-I" ignores the folder it starts in and Python's own settings, so neither can add code.
_START = f"import sys; sys.path.insert(0, {str(_BACKEND)!r}); " + (
    "from nora.documents.worker import main; main()"
)
# Hears what is being done, how much of it is finished, and how much there is.
Tell = Callable[[str, int, int], None]


@dataclass(frozen=True)
class ReadPdf:
    """What came out of a PDF."""

    pages: Handbook
    pictures: list[int]  # pages that could not be read
    jumbled: list[int]  # pages whose words are right, but may be in the wrong order


def _nobody(doing: str, done: int, of: int) -> None:
    """Used when nobody wants to hear how it is going."""


class Reader:
    """Starts a process for each PDF, and stops it if it takes too long."""

    def __init__(self, limits: Limits):
        """Keep the limits, and allow only a few processes at once."""
        self._limits = limits
        self._turns = asyncio.Semaphore(AT_ONCE)

    async def read(
        self, data: bytes, scan_reader: ScanReader | None = None, tell: Tell = _nobody
    ) -> ReadPdf:
        """The pages of a PDF. Raises Refused if it can't be used.

        A page's number is its place in the file, because many PDFs print none or start again.
        """
        limits = self._limits
        found = await self._in_turn(
            data, tell, str(limits.pages), str(limits.characters), str(limits.scans)
        )
        if problem := found.get("problem"):
            most = self._limits.scans if problem == "too_many_scans" else self._limits.pages
            raise self._refused(problem, pages=found.get("pages", 0), n=most)
        # JSON turns the page numbers into text.
        drawings = {int(number): drawing for number, drawing in found["scans"].items()}
        mixed = set(found["jumbled"])
        real_scans = {n: drawing for n, drawing in drawings.items() if n not in mixed}
        if real_scans and scan_reader is None:
            raise AssistantError(NO_KEY, 503)
        scans, again = {}, {}
        if drawings and scan_reader:
            read = await scan_reader.read(
                drawings, may_fail=mixed, tell=lambda done, of: tell("pictures", done, of)
            )
            scans = {n: read[n] for n in real_scans}
            # A jumbled page has the right words already, so a reading that differs is not used.
            checked = {n: confirmed(read[n], found["pages"][n - 1]) for n in mixed & read.keys()}
            again = {n: lines for n, lines in checked.items() if lines}
        if mixed:
            log.info("jumbled_pages found=%d put_right=%d", len(mixed), len(again))
        pages = _as_pages(found, data, scans, again)
        still = sorted(mixed - again.keys())
        if not scans:
            return ReadPdf(pages, found["pictures"], still)
        if not any(page.text.strip() for page in pages.pages):
            raise self._refused("no_words")
        if sum(reading_size(page.text) for page in pages.pages) > self._limits.characters:
            raise self._refused("too_long")
        blank = [n for n in scans if not pages.pages[n - 1].text.strip()]
        return ReadPdf(pages, sorted([*found["pictures"], *blank]), still)

    async def draw(self, data: bytes, max_pages: int) -> list[str]:
        """A picture of every page of a short PDF, such as a letter. Raises Refused if it can't.

        The pictures are JPEGs in base64, without print that a person could not see.
        """
        found = await self._in_turn(data, _nobody, DRAW, str(max_pages))
        if problem := found.get("problem"):
            raise self._refused(problem, pages=found.get("pages", 0), n=max_pages)
        return found["drawings"]

    async def _in_turn(self, data: bytes, tell: Tell, *orders: str) -> dict:
        """Run the process once there is room for it. Every kind of upload waits in one line."""
        try:
            await asyncio.wait_for(self._turns.acquire(), WAIT_S)
        except TimeoutError:
            raise AssistantError(BUSY, 503) from None
        try:
            return await self._run(data, tell, *orders)
        finally:
            self._turns.release()

    @staticmethod
    def _refused(reason: str, **values: int) -> Refused:
        """Log why a PDF can't be used, and give the message to show."""
        log.info("document_refused reason=%s", reason)
        return Refused(reason, **values)

    async def _run(self, data: bytes, tell: Tell, *orders: str) -> dict:
        """Hand the PDF to a process of its own, with its orders, and wait for the result.

        The process says when it finishes a page. One that is silent for too long is stuck.
        """
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-c",
            _START,
            *orders,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,  # its messages could quote the PDF
            env=_environment(),
            limit=LONGEST_LINE,
        )
        try:
            async with asyncio.timeout(self._limits.all_seconds):
                process.stdin.write(data)
                process.stdin.close()  # the process reads all of it before it answers
                while True:
                    async with asyncio.timeout(self._limits.seconds):
                        line = json.loads(await process.stdout.readline())
                    if "done" not in line:
                        return line
                    tell("pages", line["done"], line["of"])
        except TimeoutError:
            return {"problem": "too_slow"}
        except (
            ValueError,
            ConnectionError,
        ):  # it was stopped, or ran out of memory, before it could answer
            return {"problem": "damaged"}
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()


def _environment() -> dict[str, str]:
    """Only what Python needs to start, so the process is never handed the OpenAI key."""
    return {name: os.environ[name] for name in ("LD_LIBRARY_PATH",) if name in os.environ}


def _as_pages(
    found: dict,
    data: bytes,
    scans: dict[int, list[ScanLine]],
    again: dict[int, list[ScanLine]],
) -> Handbook:
    """The result in the shape the quote finder and the sentence check already know.

    `scans` are pages that had no words of their own. `again` are jumbled ones, now in order.
    """
    titles = [
        {"title": line.text, "level": 1, "page": number, "top": line.top / 100}
        for number, lines in scans.items()
        for line in lines
        if line.heading
    ]
    sections = [
        Section(
            title=h["title"],
            level=h["level"],
            pdf_page=h["page"],
            printed_page=h["page"],
            top=h["top"],
        )
        for h in sorted([*found["headings"], *titles], key=lambda h: (h["page"], h["top"]))
    ]
    pages, section = [], ""
    for number, text in enumerate(found["pages"], start=1):
        section = next((s.title for s in sections if s.pdf_page == number), section)
        page = Page(pdf_page=number, printed_page=number, section=section, text=text)
        if lines := scans.get(number) or again.get(number):
            page.text = "\n".join(line.text for line in lines)
            # The PDF confirmed every word of a jumbled page, so only a scan needs a warning.
            page.scan, page.from_image = lines, number in scans
        pages.append(page)
    # The name of the file is never sent here, so there is no title to keep.
    fingerprint = hashlib.sha256(data).hexdigest()
    return Handbook(title="", sha256=fingerprint, pages=pages, sections=sections)
