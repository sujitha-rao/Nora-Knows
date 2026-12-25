"""A stand-in for the agent's model, for the server tests and the browser tests."""

import itertools
import json
from collections.abc import Awaitable, Callable

from agents.items import ModelResponse
from agents.models.interface import Model
from agents.testing import assistant_message, function_call
from agents.usage import Usage

_IDS = itertools.count()  # every call needs its own id, as from the real API


def call(name: str, **arguments):
    """The model asks for one of the tools."""
    return function_call(name, arguments, call_id=f"call_{next(_IDS)}")


def last_words(text: str, *quotes: tuple[int, str], status: str = "answered", language="en"):
    """The model's last message, in the shape the job runner expects."""
    citations = [{"page": page, "quote": quote, "ages": []} for page, quote in quotes]
    reply = {"status": status, "answer": text, "language": language, "citations": citations}
    return assistant_message(json.dumps(reply))


class ScriptedAgent(Model):
    """Gives queued steps, or asks `choose` for the next one. Records what it was sent."""

    def __init__(self, choose: Callable[[list], Awaitable] | None = None):
        """Take replies from a list, or from a function that chooses."""
        self.queue: list = []
        self.requests: list[dict] = []
        self._choose = choose

    async def get_response(self, system_instructions, input, model_settings, tools, *_, **more):
        """Give the next step."""
        given = input if isinstance(input, list) else [{"role": "user", "content": input}]
        self.requests.append(
            {
                "instructions": system_instructions,
                "input": list(given),
                "settings": model_settings,
                "tools": [tool.name for tool in tools],
            }
        )
        item = await self._choose(given) if self._choose else self.queue.pop(0)
        if callable(item):
            item = await item()
        if isinstance(item, Exception):
            raise item
        return ModelResponse(output=[item], usage=Usage(), response_id=None)

    def stream_response(self, *_, **__):
        """Not used."""
        raise NotImplementedError
