"""One place that creates the OpenAI client and turns its errors into plain messages."""

import asyncio
import copy
import logging
from array import array
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import openai
from pydantic import ValidationError

from nora.config import Settings

log = logging.getLogger(__name__)

TOO_SLOW = "OpenAI is taking too long to reply. Please try again."
CUT_SHORT = "That answer was cut short. Please ask about one part of it at a time."

# Options that make newer models quicker or cheaper. Older ones refuse some, and can do without.
OPTIONAL = ("reasoning", "text", "prompt_cache_options", "prompt_cache_breakpoint", "service_tier")
_refused: dict[str, set[str]] = {}  # which of them each model has refused, learned as we go


class AssistantError(RuntimeError):
    """A failure with a message that is safe to show, and the HTTP status to use."""

    def __init__(self, message: str, status: int = 502):
        """Keep the message for the member and the HTTP status."""
        super().__init__(message)
        self.status = status


def make_client(settings: Settings) -> openai.AsyncOpenAI | None:
    """Create the client, or return None when there is no key yet."""
    if not settings.has_key:
        return None
    return openai.AsyncOpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        base_url=settings.openai_base_url,
        timeout=settings.openai_timeout_s,
        max_retries=1,
    )


async def check_models(client: openai.AsyncOpenAI, settings: Settings) -> list[str]:
    """Say which chosen models this key can't use, and what stops working. Costs nothing."""
    uses = [
        ("answer_model", settings.answer_model, "typed answers and appeal letters"),
        ("support_model", settings.support_model, "comparing answers with their quotes"),
        ("vision_model", settings.vision_model, "reading photos of letters"),
        ("search_model", settings.search_model, "searching very long PDFs by meaning"),
        ("live_model", settings.live_model, "voice and camera"),
        ("live_backend_model", settings.live_backend_model, "looking things up during a call"),
    ]

    async def problem(setting: str, model: str, feature: str) -> str | None:
        """Ask OpenAI about one model. Only a clear no counts, not a lost connection."""
        try:
            await client.models.retrieve(model)
        except (openai.NotFoundError, openai.PermissionDeniedError):
            return (
                f"This OpenAI key can't use the model \"{model}\", so {feature} won't work. "
                f"Choose another with NORA_{setting.upper()} in .env."
            )
        except openai.APIError as error:
            log.warning("model_not_checked model=%s type=%s", model, type(error).__name__)
        return None

    found = await asyncio.gather(*(problem(*use) for use in uses))
    return [text for text in found if text]


def speed(settings: Settings) -> dict:
    """What to add to a request for Fast mode. Nothing while it is off."""
    return {"service_tier": "fast"} if settings.fast_mode else {}


def _without(request: dict, refused: set[str]) -> dict:
    """The same request, less the options this model refuses."""
    kept = {name: value for name, value in request.items() if name not in refused}
    if "prompt_cache_breakpoint" in refused:  # this one sits inside the messages
        kept["input"] = copy.deepcopy(kept["input"])
        for message in kept["input"]:
            for part in message["content"] if isinstance(message["content"], list) else []:
                part.pop("prompt_cache_breakpoint", None)
    return kept


async def _once(client, request: dict, on_text: Callable[[str], None] | None):
    """Make the call. With `on_text`, hand over the reply so far each time it grows."""
    if on_text is None:
        return await client.responses.parse(**request)
    text = ""
    async with client.responses.stream(**request) as events:
        async for event in events:
            if event.type == "response.output_text.delta":
                text += event.delta
                on_text(text)
        return await events.get_final_response()


async def call_model(client, request: dict, on_text: Callable[[str], None] | None = None):
    """Call the model, leaving out any option it turns out not to support."""
    refused = _refused.setdefault(request["model"], set())
    while True:
        try:
            return await _once(client, _without(request, refused), on_text)
        except openai.BadRequestError as error:
            option = (error.param or "").split(".")[0]
            if option not in OPTIONAL or option in refused:
                raise
            log.warning("option_left_out model=%s option=%s", request["model"], option)
            refused.add(option)


async def ask_model(
    client,
    settings: Settings,
    budget,
    action: str,
    on_text: Callable[[str], None] | None = None,
    **request,
):
    """Make one structured call: within the budget, within the time limit, with plain errors."""
    if budget:
        budget.check()
    with friendly_errors(action):
        # The library's own limit starts again on every retry, so this one covers them all.
        async with asyncio.timeout(settings.openai_timeout_s):
            response = await call_model(client, request, on_text)
    if budget:
        # OpenAI says how it really ran the request, which decides the price.
        tier = getattr(response, "service_tier", None)
        budget.add_tokens(request["model"], response.usage, tier)
    return response


async def load_prompt(client, settings: Settings, budget, **request) -> bool:
    """Have OpenAI save the start of a prompt for later requests, without writing a reply.

    Returns whether it worked. Nobody is waiting for this, so a failure is only logged. Options
    are never dropped here: without them, the model would write an answer to no question.
    """
    if _refused.get(request["model"]):
        return False  # an older model, whose real requests look different from this one
    try:
        budget.check()
        async with asyncio.timeout(settings.openai_timeout_s):
            response = await client.responses.parse(**request)
    except (AssistantError, openai.APIError, TimeoutError) as error:
        log.warning("prompt_not_loaded type=%s", type(error).__name__)
        return False
    budget.add_tokens(request["model"], response.usage, getattr(response, "service_tier", None))
    return True


async def embed(client, settings: Settings, budget, texts: list[str], numbers: int) -> list[array]:
    """Describe the meaning of each text with `numbers` numbers. Close meanings get close ones."""
    if budget:
        budget.check()
    with friendly_errors("search this PDF"):
        async with asyncio.timeout(settings.openai_timeout_s):
            reply = await client.embeddings.create(
                model=settings.search_model, input=texts, dimensions=numbers
            )
    if budget:
        budget.add_embedding(settings.search_model, reply.usage.prompt_tokens)
    return [array("f", one.embedding) for one in reply.data]


@contextmanager
def friendly_errors(action: str) -> Iterator[None]:
    """Log the technical cause (never the member's words) and raise a plain message."""
    try:
        yield
    except TimeoutError as error:
        log.error("openai_too_slow action=%s", action)
        raise AssistantError(TOO_SLOW, 504) from error
    except ValidationError as error:
        # The reply stopped part-way. Its text could quote the member, so only the kind is logged.
        log.error("openai_reply_cut_short action=%s", action)
        raise AssistantError(CUT_SHORT) from error
    except openai.APIError as error:
        status = getattr(error, "status_code", None)
        log.error(
            "openai_error action=%s type=%s status=%s code=%s request_id=%s",
            action,
            type(error).__name__,
            status,
            getattr(error, "code", None),
            getattr(error, "request_id", None),
        )
        # Name the causes the owner can fix. Anything else gets a general message.
        if getattr(error, "code", None) == "incorrect_hostname":
            raise AssistantError(
                "This OpenAI key belongs to a regional project. Set OPENAI_BASE_URL in .env "
                "(for the US: https://us.api.openai.com/v1).",
                503,
            ) from error
        if isinstance(error, openai.AuthenticationError):
            raise AssistantError("OpenAI did not accept the API key in .env.", 503) from error
        if isinstance(error, openai.APITimeoutError):
            raise AssistantError(TOO_SLOW, 504) from error
        if isinstance(error, openai.RateLimitError):
            raise AssistantError(
                "OpenAI is refusing requests: the account is out of credit or too busy.", 503
            ) from error
        if isinstance(error, (openai.PermissionDeniedError, openai.NotFoundError)):
            raise AssistantError(
                f"This OpenAI account cannot use the model needed to {action}.", 503
            ) from error
        raise AssistantError(f"Nora could not {action} just now. Please try again.") from error
