"""Turns an uploaded PDF into pages that can be searched and quoted, without trusting the file."""

import asyncio
import hashlib
import json
import logging
import os
import sys
from pathlib import Path

from nora.documents.limits import BUSY, Limits, Refused
from nora.handbook.models import Handbook, Page, Section
from nora.openai_client import AssistantError

log = logging.getLogger(__name__)

AT_ONCE = 2  # PDFs being read at the same time
WAIT_S = 15  # how long another one waits for its turn
_BACKEND = Path(__file__).resolve().parents[2]
# "-I" ignores the folder it starts in and Python's own settings, so neither can add code.
_START = f"import sys; sys.path.insert(0, {str(_BACKEND)!r}); " + (
    "from nora.documents.worker import main; main()"
)


class Reader:
    """Starts a process for each PDF, and stops it if it takes too long."""

    def __init__(self, limits: Limits):
        """Keep the limits, and allow only a few processes at once."""
        self._limits = limits
        self._turns = asyncio.Semaphore(AT_ONCE)

    async def read(self, data: bytes) -> tuple[Handbook, list[int]]:
        """The pages of a PDF, and which of them are pictures. Raises Refused if it can't be used.

        A page's number is its place in the file, because many PDFs print none or start again.
        """
        try:
            await asyncio.wait_for(self._turns.acquire(), WAIT_S)
        except TimeoutError:
            raise AssistantError(BUSY, 503) from None
        try:
            found = await self._run(data)
        finally:
            self._turns.release()
        if problem := found.get("problem"):
            log.info("document_refused reason=%s", problem)
            raise Refused(problem, pages=found.get("pages", 0), n=self._limits.pages)
        return _as_pages(found, data), found["pictures"]

    async def _run(self, data: bytes) -> dict:
        """Hand the PDF to a process of its own and wait for the result."""
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-c",
            _START,
            str(self._limits.pages),
            str(self._limits.characters),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,  # its messages could quote the PDF
            env=_environment(),
        )
        try:
            async with asyncio.timeout(self._limits.seconds):
                output, _ = await process.communicate(data)
            return json.loads(output)
        except TimeoutError:
            return {"problem": "too_slow"}
        except ValueError:  # it was stopped, or ran out of memory, before it could answer
            return {"problem": "damaged"}
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()


def _environment() -> dict[str, str]:
    """Only what Python needs to start, so the process is never handed the OpenAI key."""
    return {name: os.environ[name] for name in ("LD_LIBRARY_PATH",) if name in os.environ}


def _as_pages(found: dict, data: bytes) -> Handbook:
    """The result in the shape the quote finder and the sentence check already know."""
    sections = [
        Section(
            title=h["title"],
            level=h["level"],
            pdf_page=h["page"],
            printed_page=h["page"],
            top=h["top"],
        )
        for h in found["headings"]
    ]
    pages, section = [], ""
    for number, text in enumerate(found["pages"], start=1):
        section = next((s.title for s in sections if s.pdf_page == number), section)
        pages.append(Page(pdf_page=number, printed_page=number, section=section, text=text))
    # The name of the file is never sent here, so there is no title to keep.
    fingerprint = hashlib.sha256(data).hexdigest()
    return Handbook(title="", sha256=fingerprint, pages=pages, sections=sections)
