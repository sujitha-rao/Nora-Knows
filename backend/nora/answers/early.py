"""Check each sentence of an answer while the rest of the reply still arrives.

The model writes its answer and quotes first, then its follow-up questions and other notes. The
sentence check needs only the first part, so it can start then and save about half a second.

An early result counts only if the finished draft has the very same answer, quotes and facts. If
anything differs, it is dropped and the check runs again, so this can never let more through.
"""

import asyncio
import json
from collections.abc import Callable
from contextvars import copy_context

from nora.answers.schemas import Citation, ModelAnswer, Status
from nora.answers.support import Doubt, SupportChecker
from nora.answers.verify import Known

# What the reply holds once the answer is finished. A quote inside a text is escaped, so words of
# the answer can't look like this.
_NEXT = '"language":'

Checked = tuple[str, list[Citation], list[str]]


def _written(text: str) -> ModelAnswer | None:
    """The finished first part of a reply, or None if there is nothing to check in it."""
    try:
        part = json.loads(text[: text.rindex(_NEXT)].rstrip().rstrip(",") + "}")
        return ModelAnswer(
            status=part["status"],
            citations=part["citations"],
            answer=part["answer"],
            language="en",
            letter=None,
            event=None,
            job=None,
            web_query=None,
            may_keep_service=False,
            follow_ups=[],
        )
    except (ValueError, KeyError):
        return None  # another order, or cut short. The check then runs at its usual time


class EarlyCheck:
    """The sentence check for one question. Use it in a `with` block, so nothing is left running."""

    def __init__(
        self,
        support: SupportChecker,
        check: Callable[[ModelAnswer, Known], Checked],
        about: list[int],
        enabled: bool,
    ):
        """`check` is the check made by code. `about` lists pages the question is about."""
        self.known = Known()  # set as soon as it is known, and again if due dates are added
        self._support = support
        self._check = check
        self._about = about
        self._enabled = enabled
        self._task: asyncio.Task[list[Doubt]] | None = None
        self._given: tuple | None = None
        self._context = copy_context()  # so its steps appear beside the draft in a trace

    def __enter__(self) -> "EarlyCheck":
        """Nothing runs yet."""
        return self

    def __exit__(self, *_) -> None:
        """Stop a check that nobody will read."""
        self._drop()

    def _drop(self) -> None:
        """Forget the last early check, and stop it if it still runs."""
        if self._task and not self._task.cancel() and not self._task.cancelled():
            self._task.exception()  # it had ended. Looking at a failure keeps it out of the log
        self._task = self._given = None

    def watch(self) -> Callable[[str], None] | None:
        """What to call with each longer piece of a new draft. None if checks don't start early."""
        self._drop()
        if not self._enabled:
            return None
        tried = False

        def seen(text: str) -> None:
            """Start the check once, as soon as the answer is finished."""
            nonlocal tried
            if tried or _NEXT not in text:
                return
            tried = True
            draft = _written(text)
            if draft is None or draft.status != Status.ANSWERED:
                return
            answer, citations, problems = self._check(draft, self.known)
            if problems:
                return  # it will be sent back anyway
            self._given = (answer, citations, self.known.facts)
            self._task = asyncio.create_task(self._ask(*self._given), context=self._context)

        return seen

    async def _ask(self, answer: str, citations: list[Citation], facts: str) -> list[Doubt]:
        """Run the check itself."""
        return await self._support.doubts(answer, citations, facts, also=self._about)

    async def doubts(self, answer: str, citations: list[Citation]) -> list[Doubt]:
        """What the check found in this answer, early if it was about exactly the same."""
        given = (answer, citations, self.known.facts)
        if self._task and self._given == given:
            return await self._task
        self._drop()
        return await self._ask(*given)
