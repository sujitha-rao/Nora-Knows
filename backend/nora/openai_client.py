"""One place that creates the OpenAI client and turns its errors into plain messages."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

import openai

from nora.config import Settings

log = logging.getLogger(__name__)


class AssistantError(RuntimeError):
    """A failure with a message that is safe to show, and the HTTP status to use."""

    def __init__(self, message: str, status: int = 502):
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
        max_retries=2,
    )


@contextmanager
def friendly_errors(action: str) -> Iterator[None]:
    """Log the technical cause (never the member's words) and raise a plain message."""
    try:
        yield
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
        if isinstance(error, openai.RateLimitError):
            raise AssistantError(
                "OpenAI is refusing requests: the account is out of credit or too busy.", 503
            ) from error
        if isinstance(error, (openai.PermissionDeniedError, openai.NotFoundError)):
            raise AssistantError(
                f"This OpenAI account cannot use the model needed to {action}.", 503
            ) from error
        raise AssistantError(f"Nora could not {action} just now. Please try again.") from error
