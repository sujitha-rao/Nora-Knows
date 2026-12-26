"""A stand-in for the agent's model, for the server tests and the browser tests."""

import itertools
import json
from collections.abc import Awaitable, Callable
from types import SimpleNamespace

from openai.types.responses import (
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputText,
)

_IDS = itertools.count()  # every call needs its own id, as from the real API


def call(name: str, **arguments):
    """The model asks for one of the tools."""
    return ResponseFunctionToolCall(
        type="function_call",
        call_id=f"call_{next(_IDS)}",
        name=name,
        arguments=json.dumps(arguments),
    )


def last_words(text: str, *quotes: tuple[int, str], status: str = "answered", language="en"):
    """The model's last message, in the shape the job runner expects."""
    citations = [{"page": page, "quote": quote, "ages": []} for page, quote in quotes]
    reply = {"status": status, "answer": text, "language": language, "citations": citations}
    return ResponseOutputMessage(
        type="message",
        id=f"msg_{next(_IDS)}",
        role="assistant",
        status="completed",
        content=[ResponseOutputText(type="output_text", text=json.dumps(reply), annotations=[])],
    )


class ScriptedAgent:
    """Gives queued steps, or asks `choose` for the next one. Records what it was sent."""

    def __init__(self, choose: Callable[[list], Awaitable] | None = None):
        """Take replies from a list, or from a function that chooses."""
        self.queue: list = []
        self.requests: list[dict] = []
        self._choose = choose

    async def next_step(self, instructions: str, items: list[dict], tools: list[dict]):
        """Give the next step."""
        self.requests.append(
            {
                "instructions": instructions,
                "input": list(items),
                "tools": [tool["name"] for tool in tools],
            }
        )
        item = await self._choose(items) if self._choose else self.queue.pop(0)
        if callable(item):
            item = await item()
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(output=[item], usage=None)
