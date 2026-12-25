"""The model that picks the agent's next step. Each call is counted, timed and never stored."""

import asyncio
from typing import Literal, Protocol

from openai import AsyncOpenAI, pydantic_function_tool
from pydantic import BaseModel, ConfigDict

from nora.agent.job import MAX_MODEL_CALLS, Job
from nora.answers.schemas import ModelCitation
from nora.config import Settings
from nora.openai_client import AssistantError, call_model, friendly_errors
from nora.spending import Budget
from nora.tracing import step

TOO_MANY_STEPS = "That took more steps than I allow myself, so I stopped. Please ask for one part."


class AgentReply(BaseModel):
    """The agent's last message, before it is checked."""

    model_config = ConfigDict(extra="forbid")
    status: Literal["answered", "needs_detail", "emergency"]
    answer: str
    language: str
    citations: list[ModelCitation]


# The shape that the last message must have, in OpenAI's strict form.
LAST_MESSAGE = {
    "type": "json_schema",
    "name": "final_output",
    "strict": True,
    "schema": pydantic_function_tool(AgentReply)["function"]["parameters"],
}


class StepModel(Protocol):
    """Anything that can pick the next step: OpenAI, or a stand-in for the tests."""

    async def next_step(self, instructions: str, items: list[dict], tools: list[dict]):
        """Give one reply, which asks for a tool or is the last message."""


class OpenAIStepModel:
    """Asks OpenAI for the next step."""

    def __init__(self, client: AsyncOpenAI, settings: Settings):
        """Keep the client and the settings."""
        self._client = client
        self._settings = settings

    async def next_step(self, instructions: str, items: list[dict], tools: list[dict]):
        """Make one call. An option that an older model refuses is left out."""
        request = {
            "model": self._settings.answer_model,
            "instructions": instructions,
            "input": items,
            "tools": tools,
            "store": False,  # OpenAI keeps no copy
            "parallel_tool_calls": False,
            "reasoning": {"effort": self._settings.reasoning_effort},
            "text": {"verbosity": "low", "format": LAST_MESSAGE},
            "max_output_tokens": self._settings.max_output_tokens,
        }
        return await call_model(self._client, request)


class CarefulModel:
    """Wraps the model, so that no call can skip a limit."""

    def __init__(self, inner: StepModel, settings: Settings, budget: Budget | None):
        """Wrap a model so that every call is counted and limited."""
        self._inner = inner
        self._settings = settings
        self._budget = budget

    async def next_step(self, job: Job, instructions: str, items: list[dict], tools: list[dict]):
        """Make one call, within the budget, the number of steps and the time limit."""
        if job.model_calls >= MAX_MODEL_CALLS:
            raise AssistantError(TOO_MANY_STEPS)
        if self._budget:
            self._budget.check()
        job.model_calls += 1
        name = self._settings.answer_model
        with step("Decide the next step", "LLM") as trace, friendly_errors("do that job"):
            trace.model(name)
            trace.content(given=str(items))
            async with asyncio.timeout(self._settings.openai_timeout_s):
                response = await self._inner.next_step(instructions, items, tools)
            trace.model(name, response.usage)
            trace.content(gave=str([getattr(i, "arguments", i) for i in response.output]))
        if self._budget:
            self._budget.add_tokens(name, response.usage)
        return response
