"""Things kept in memory for a short time, each for one signed-in browser only.

Used for a paused job and for an offered web search. Nothing here is written to disk, and a restart
forgets it all.
"""

import secrets
import time
from collections import OrderedDict


class Held[T]:
    """Keeps values by a random id. Taking one removes it, so it can only be used once."""

    def __init__(self, seconds: float, per_owner: int, limit: int):
        """Set how long to keep things, how many for each person, and how many in all."""
        self._seconds = seconds
        self._per_owner = per_owner
        self._limit = limit
        self._kept: OrderedDict[str, tuple[str, float, T]] = OrderedDict()  # oldest first

    def __len__(self) -> int:
        """How many are being kept."""
        self._forget_old()
        return len(self._kept)

    def put(self, owner: str, value: T) -> str:
        """Keep a value for its owner. The oldest makes way when there are too many."""
        self._forget_old()
        theirs = [key for key, (who, _, _) in self._kept.items() if who == owner]
        for key in theirs[: max(0, len(theirs) - self._per_owner + 1)]:
            del self._kept[key]
        while len(self._kept) >= self._limit:
            self._kept.popitem(last=False)
        key = secrets.token_urlsafe(24)
        self._kept[key] = (owner, time.monotonic() + self._seconds, value)
        return key

    def take(self, owner: str, key: str) -> T | None:
        """Remove and return a value. None if it is gone, too old, or somebody else's."""
        self._forget_old()
        found = self._kept.get(key)
        if found is None or found[0] != owner:
            return None
        del self._kept[key]
        return found[2]

    def drop(self, owner: str) -> None:
        """Forget everything kept for someone who has left."""
        for key in [key for key, (who, _, _) in self._kept.items() if who == owner]:
            del self._kept[key]

    def _forget_old(self) -> None:
        """Remove whatever has been waiting too long."""
        now = time.monotonic()
        while self._kept and next(iter(self._kept.values()))[1] <= now:
            self._kept.popitem(last=False)
