"""A daily limit on what Nora can spend at OpenAI, shared by everyone who uses her.

The count is an estimate kept in memory, so a restart sets it back to zero. Set a limit on the
OpenAI project too, which nothing here can get around.
"""

import logging
from datetime import date

from nora.config import Settings
from nora.deadlines import today_in
from nora.openai_client import AssistantError
from nora.tracing import CAMERA_PER_MINUTE, VOICE_PER_MINUTE

log = logging.getLogger(__name__)

# OpenAI's prices on December 23, 2026, in dollars per million tokens:
# new input, input read from the cache, input saved to the cache, output.
PRICES = {
    "gpt-6.2-astra": (8.00, 0.40, 10.00, 40.00),
    "gpt-6.2-sol": (2.00, 0.10, 2.50, 10.00),
    "gpt-6-luna": (0.10, 0.01, 0.125, 0.50),
}
# Models that only compare meanings have one price, in dollars per million tokens.
# In Fast mode every one of those costs twice as much. OpenAI's replies call it by either name.
FAST_TIERS, FAST_TIMES = ("fast", "priority"), 2
EMBEDDING_PRICES = {"text-embedding-3-small": 0.02, "text-embedding-3-large": 0.13}
WEB_SEARCH_FEE = 0.01  # for each search, on top of the tokens
UNKNOWN_MODEL = (10.00, 10.00, 10.00, 50.00)  # deliberately high, so the limit still holds

LIMIT_REACHED = "Nora has reached her spending limit for today. Please try again tomorrow."
SHARE_REACHED = (
    "Nora has reached today's limit for uploaded PDFs. The handbook still works. Please try your "
    "PDF again tomorrow."
)


class Budget:
    """Adds up today's spending and refuses new work once the limit is reached."""

    def __init__(self, settings: Settings):
        """Start the day with nothing spent."""
        self._settings = settings
        self._day: date | None = None
        self._spent = 0.0

    @property
    def spent(self) -> float:
        """Dollars spent so far today, by our own estimate."""
        today = today_in(self._settings.timezone)
        if today != self._day:
            self._day, self._spent = today, 0.0
        return self._spent

    def check(self) -> None:
        """Stop before a call that the limit no longer covers."""
        limit = self._settings.daily_budget_usd
        if limit and self.spent >= limit:
            log.warning("daily_budget_reached limit_usd=%.2f", limit)
            raise AssistantError(LIMIT_REACHED, 503)

    def add_tokens(self, model: str, usage, tier: str | None = None) -> float:
        """Count one finished call that is billed by token. Returns its cost in dollars.

        `tier` is the speed OpenAI says it used. A Fast request it slowed down has the usual price.
        """
        if usage is None:
            return 0.0
        fresh, read, saved, out = PRICES.get(model, UNKNOWN_MODEL)
        details = usage.input_tokens_details
        new = usage.input_tokens - details.cached_tokens - details.cache_write_tokens
        cost = (
            new * fresh
            + details.cached_tokens * read
            + details.cache_write_tokens * saved
            + usage.output_tokens * out
        ) / 1_000_000
        if tier in FAST_TIERS:
            cost *= FAST_TIMES
        self._spent = self.spent + cost
        return cost

    def add_embedding(self, model: str, tokens: int) -> float:
        """Count one request for the meaning of some texts. Returns its cost in dollars."""
        cost = tokens * EMBEDDING_PRICES.get(model, UNKNOWN_MODEL[0]) / 1_000_000
        self._spent = self.spent + cost
        return cost

    def add_searches(self, count: int) -> None:
        """Count the fee for web searches."""
        self._spent = self.spent + count * WEB_SEARCH_FEE

    def add_call(self) -> None:
        """Count a voice call at its full length with the camera on.

        Only the browser knows when a call really ended, and a browser can lie about it.
        """
        minutes = self._settings.live_max_seconds / 60
        self._spent = self.spent + minutes * (VOICE_PER_MINUTE + CAMERA_PER_MINUTE)


class Share:
    """A part of the daily limit, so that one feature can't use up what the others need."""

    def __init__(self, budget: Budget, part: float, settings: Settings):
        """`part` is a fraction of the daily limit, such as 0.5."""
        self._budget = budget
        self._part = part
        self._settings = settings
        self._day: date | None = None
        self._spent = 0.0

    @property
    def spent(self) -> float:
        """Dollars this feature has spent so far today."""
        today = today_in(self._settings.timezone)
        if today != self._day:
            self._day, self._spent = today, 0.0
        return self._spent

    def check(self) -> None:
        """Stop before a call that this part, or the whole limit, no longer covers."""
        self._budget.check()
        limit = self._settings.daily_budget_usd * self._part
        if self._settings.daily_budget_usd and self.spent >= limit:
            log.warning("share_of_budget_reached limit_usd=%.2f", limit)
            raise AssistantError(SHARE_REACHED, 503)

    def add_tokens(self, model: str, usage, tier: str | None = None) -> float:
        """Count one finished call, here and in the whole."""
        cost = self._budget.add_tokens(model, usage, tier)
        self._spent = self.spent + cost
        return cost

    def add_embedding(self, model: str, tokens: int) -> float:
        """Count one request for the meaning of some texts, here and in the whole."""
        cost = self._budget.add_embedding(model, tokens)
        self._spent = self.spent + cost
        return cost
