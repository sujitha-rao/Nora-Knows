"""The text of uploaded PDFs, kept in memory for a while, each for one signed-in browser only."""

import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass, field

from nora.documents.search import Index
from nora.handbook.models import Handbook

PER_OWNER = 3
IN_ALL = 30


@dataclass
class Document:
    """One uploaded PDF, as text. The file itself is never kept."""

    owner: str
    pages: Handbook
    index: Index | None = None  # only for a PDF too long to be read whole
    id: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    # Marks where the PDF's words begin and end. The PDF can't fake it, because it is random.
    fence: str = field(default_factory=lambda: secrets.token_hex(8))
    # Looked up on each call, so that tests can replace the clock.
    used: float = field(default_factory=lambda: time.monotonic())


class Documents:
    """Finds a document by its id and its owner. Nothing is ever written to the disk."""

    def __init__(self, idle_s: float):
        """`idle_s` is how long a document stays after it was last used."""
        self._idle_s = idle_s
        self._kept: OrderedDict[str, Document] = OrderedDict()  # the one not used longest first

    def __len__(self) -> int:
        """How many are being kept."""
        self.forget_old()
        return len(self._kept)

    def add(self, owner: str, pages: Handbook, index: Index | None = None) -> Document:
        """Keep a document. The one not used longest makes way when there are too many."""
        self.forget_old()
        theirs = [key for key, one in self._kept.items() if one.owner == owner]
        for key in theirs[: max(0, len(theirs) - PER_OWNER + 1)]:
            del self._kept[key]
        while len(self._kept) >= IN_ALL:
            self._kept.popitem(last=False)
        document = Document(owner, pages, index)
        self._kept[document.id] = document
        return document

    def get(self, owner: str, key: str) -> Document | None:
        """The document, which then stays longer. None if it is gone or somebody else's."""
        self.forget_old()
        found = self._kept.get(key)
        if found is None or not owner or found.owner != owner:
            return None
        found.used = time.monotonic()
        self._kept.move_to_end(key)
        return found

    def remove(self, owner: str, key: str) -> None:
        """Forget one document, if it is this owner's."""
        if (found := self._kept.get(key)) and found.owner == owner:
            del self._kept[key]

    def drop(self, owner: str) -> None:
        """Forget everything of someone who has left."""
        for key in [key for key, one in self._kept.items() if one.owner == owner]:
            del self._kept[key]

    def forget_old(self) -> None:
        """Remove what nobody has used for a while. main.py calls this every minute too."""
        before = time.monotonic() - self._idle_s
        while self._kept and next(iter(self._kept.values())).used <= before:
            self._kept.popitem(last=False)
