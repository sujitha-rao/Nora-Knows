"""The model the agent uses: counted against the daily budget, timed, traced and never stored."""

import asyncio
import dataclasses
from collections.abc import AsyncIterator

import openai
from agents import ModelSettings
from agents.models.interface import Model

from nora.agent.job import MAX_MODEL_CALLS, Job
from nora.config import Settings
from nora.openai_client import AssistantError, friendly_errors
from nora.spending import Budget
from nora.tracing import step

TOO_MANY_STEPS = "That took more steps than I allow myself, so I stopped. Please ask for one part."


class CarefulModel(Model):
    """Wraps the library's own model, so that no call can skip a limit."""

    def __init__(self, inner: Model, settings: Settings, budget: Budget | None, job: Job):
        """Wrap OpenAI's client so that every call is counted and limited."""
        self._inner = inner
        self._settings = settings
        self._budget = budget
        self._job = job

    async def get_response(
        self, system_instructions, input, model_settings: ModelSettings, *rest, **more
    ):
        """Make one call, within the budget, the number of steps and the time limit."""
        if self._job.model_calls >= MAX_MODEL_CALLS:
            raise AssistantError(TOO_MANY_STEPS)
        if self._budget:
            self._budget.check()
        self._job.model_calls += 1
        name = self._settings.answer_model
        with step("Decide the next step", "LLM") as trace, friendly_errors("do that job"):
            trace.model(name)
            trace.content(given=str(input))
            async with asyncio.timeout(self._settings.openai_timeout_s):
                response = await self._call(system_instructions, input, model_settings, rest, more)
            trace.model(name, response.usage)
            trace.content(gave=str([getattr(i, "arguments", i) for i in response.output]))
        if self._budget:
            self._budget.add_tokens(name, response.usage)
        return response

    async def _call(self, instructions, input, model_settings: ModelSettings, rest, more):
        """Call the model. Older ones refuse the options for reasoning and length."""
        try:
            return await self._inner.get_response(
                instructions, input, model_settings, *rest, **more
            )
        except openai.BadRequestError as error:
            if (error.param or "").split(".")[0] not in ("reasoning", "text"):
                raise
            plain = dataclasses.replace(model_settings, reasoning=None, verbosity=None)
            return await self._inner.get_response(instructions, input, plain, *rest, **more)

    def stream_response(self, *_, **__) -> AsyncIterator:
        """Not used: the page is shown finished steps, not half-written words."""
        raise NotImplementedError
