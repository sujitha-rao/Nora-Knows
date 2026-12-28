"""Record what Nora does, step by step, for the Arize Phoenix dashboard. Off unless switched on.

Traces hold timings, token counts and outcomes. What a member wrote or a letter said is left out
unless NORA_TRACE_CONTENT is on, which is only for made-up test data. Photos are never recorded.
"""

import logging
import socket
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal
from urllib.parse import urlsplit

from nora.config import Settings

log = logging.getLogger(__name__)

# The kinds of step Phoenix knows, each with its own icon.
Kind = Literal["CHAIN", "LLM", "TOOL", "GUARDRAIL", "EVALUATOR"]

# The only facts a step may carry. Anything else is refused, so a new note can't leak by accident.
FACTS = frozenset(
    {
        "attempts",
        "camera_seconds",
        "citations",
        "crisis",
        "ended_by",
        "estimated_voice_cost_usd",
        "favorable",
        "has_date",
        "heads_up",
        "highlighted",
        "history_turns",
        "job",
        "keep_services",
        "language",
        "letter_type",
        "model_calls",
        "pages",
        "problems",
        "readable",
        "reply",
        "ruling",
        "scanned_pages",
        "seconds",
        "sentences",
        "skipped",
        "sources",
        "sources_refused",
        "status",
        "support",
        "tool_calls",
        "used_member_words",
        "waiting_for_member",
        "withheld",
    }
)

# OpenAI's price for gpt-live-1.2 per minute on December 23, 2026. Phoenix can only price tokens.
VOICE_PER_MINUTE = 0.05
CAMERA_PER_MINUTE = 0.02

# Set for each request by web.py, and added to every step that belongs to it.
request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
conversation_id: ContextVar[str | None] = ContextVar("conversation_id", default=None)
# Set while Nora works on an uploaded PDF. Its words are never recorded, whatever the settings say.
_private: ContextVar[bool] = ContextVar("private", default=False)

_tracer = None  # None while tracing is off, which makes every step below do nothing
_provider = None
_keep_content = False


@contextmanager
def private() -> Iterator[None]:
    """Record steps inside this block without any words, even if NORA_TRACE_CONTENT is on."""
    token = _private.set(True)
    try:
        yield
    finally:
        _private.reset(token)


class Step:
    """One recorded step. With tracing off it has no span, and its methods do nothing."""

    def __init__(self, span=None):
        """Keep the span, if there is one."""
        self._span = span
        self._failed = False

    @property
    def place(self):
        """Where this step is, so a later request can add steps beneath it."""
        return self._span.get_span_context() if self._span else None

    def note(self, **facts: str | int | float | bool | None) -> None:
        """Add facts from the list above. Never pass anything a member wrote."""
        if unknown := facts.keys() - FACTS:
            raise ValueError(f"Add these to FACTS after checking they are safe: {sorted(unknown)}")
        if self._span:
            for name, value in facts.items():
                if value is not None:
                    self._span.set_attribute(f"nora.{name}", value)

    def content(self, given: str | None = None, gave: str | None = None) -> None:
        """Offer the words themselves. They are dropped unless NORA_TRACE_CONTENT is on."""
        if self._span and _keep_content and not _private.get():
            if given is not None:
                self._span.set_attribute("input.value", given)
            if gave is not None:
                self._span.set_attribute("output.value", gave)

    def model(self, name: str, usage=None) -> None:
        """Name the model and add its token counts, which Phoenix turns into a cost."""
        if not self._span:
            return
        self._span.set_attribute("llm.model_name", name)
        self._span.set_attribute("llm.provider", "openai")
        if usage is None:
            return
        into, out = usage.input_tokens_details, usage.output_tokens_details
        counts = {
            "prompt": usage.input_tokens,
            "completion": usage.output_tokens,
            "total": usage.total_tokens,
            "prompt_details.cache_read": into.cached_tokens,
            "prompt_details.cache_write": into.cache_write_tokens,
            "completion_details.reasoning": out.reasoning_tokens,
        }
        for key, count in counts.items():
            self._span.set_attribute(f"llm.token_count.{key}", count)

    def fail(self, reason: str) -> None:
        """Mark the step red. The reason is fixed text or an error's type, never its message."""
        self._failed = True
        if self._span:
            from opentelemetry.trace import StatusCode

            self._span.set_status(StatusCode.ERROR, reason)

    def finish(self) -> None:
        """Mark the step green, unless something already marked it red."""
        if self._span and not self._failed:
            from opentelemetry.trace import StatusCode

            self._span.set_status(StatusCode.OK)


@contextmanager
def step(name: str, kind: Kind, under=None) -> Iterator[Step]:
    """Time a piece of work. Steps started inside it appear beneath it in Phoenix.

    `under` is the place of an earlier step, for a job that goes on after the member replies.
    """
    if _tracer is None:
        yield Step()
        return
    from opentelemetry import trace

    context = trace.set_span_in_context(trace.NonRecordingSpan(under)) if under else None
    # The library would copy error messages into the trace, and those can quote a member.
    with _tracer.start_as_current_span(
        name,
        context=context,
        attributes=_common(kind),
        record_exception=False,
        set_status_on_exception=False,
    ) as span:
        current = Step(span)
        try:
            yield current
            current.finish()
        except BaseException as error:
            current.fail(type(error.__cause__ or error).__name__)
            raise


def record_call(
    *,
    model: str,
    backend_model: str,
    seconds: float,
    camera_seconds: float,
    ended_by: str,
    tool_calls: int,
    usage,
) -> None:
    """Add a finished voice call, from the numbers the browser reports when it ends."""
    if _tracer is None:
        return
    from opentelemetry import trace

    ended = time.time_ns()
    started = ended - int(seconds * 1e9)
    span = _tracer.start_span("Voice call", attributes=_common("CHAIN"), start_time=started)
    call = Step(span)
    cost = (seconds * VOICE_PER_MINUTE + camera_seconds * CAMERA_PER_MINUTE) / 60
    call.note(
        seconds=round(seconds, 1),
        camera_seconds=round(camera_seconds, 1),
        ended_by=ended_by,
        tool_calls=tool_calls,
        estimated_voice_cost_usd=round(cost, 4),
    )
    span.set_attribute("nora.voice_model", model)
    if ended_by in ("connection_lost", "content"):
        call.fail(ended_by)
    call.finish()
    # The helper that picks tools bills by token, so it gets its own step with a cost.
    if usage.total_tokens:
        inside = trace.set_span_in_context(span)
        helper = _tracer.start_span(
            "Choose tools", context=inside, attributes=_common("LLM"), start_time=started
        )
        choices = Step(helper)
        choices.model(backend_model, usage)
        choices.finish()
        helper.end(ended)
    span.end(ended)


def start(settings: Settings, project: str = "nora-knows", exporter=None) -> bool:
    """Switch tracing on if the settings ask for it. Tests pass their own exporter."""
    global _tracer, _provider, _keep_content
    if not settings.tracing:
        return False
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        log.warning("tracing_off reason=not_installed fix='pip install -e \".[tracing]\"'")
        return False

    stop()  # so starting twice doesn't record everything twice
    address = urlsplit(settings.trace_url)
    local = address.hostname in ("localhost", "127.0.0.1", "::1")
    # Members' words may be recorded only on this computer, whatever the settings say.
    _keep_content = settings.trace_content and local
    if settings.trace_content and not local:
        log.warning("trace_content_off reason=dashboard_is_not_on_this_computer")

    if exporter is None:
        exporter = OTLPSpanExporter(endpoint=settings.trace_url, timeout=3)
        # Without a dashboard the exporter repeats a long error. One line here says it better.
        logging.getLogger("opentelemetry.exporter").setLevel(logging.CRITICAL)
        port = address.port or (443 if address.scheme == "https" else 80)
        try:
            socket.create_connection((address.hostname, port), timeout=1).close()
        except OSError:
            log.warning("tracing_dashboard_not_found url=%s", settings.trace_url)
    _provider = TracerProvider(resource=Resource.create({"openinference.project.name": project}))
    _provider.add_span_processor(BatchSpanProcessor(exporter))
    _tracer = _provider.get_tracer("nora")
    log.info("tracing_on url=%s content=%s", settings.trace_url, _keep_content)
    return True


def stop() -> None:
    """Send what is waiting, then switch tracing off."""
    global _tracer, _provider, _keep_content
    if _provider:
        _provider.shutdown()
    _tracer = _provider = None
    _keep_content = False


def _common(kind: Kind) -> dict[str, str]:
    """What every step carries: its kind, and the random ids that tie it to a request."""
    found = {
        "openinference.span.kind": kind,
        "session.id": conversation_id.get(),  # groups one conversation under Sessions
        "nora.request_id": request_id.get(),  # matches the log line
    }
    return {name: value for name, value in found.items() if value}
