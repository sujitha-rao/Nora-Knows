"""Start live sessions for the browser without ever giving it the API key."""

import asyncio
import logging

from openai import AsyncOpenAI

from nora.answers.schemas import Language, Turn
from nora.config import Settings
from nora.deadlines import long_date, today_in
from nora.live import prompts
from nora.openai_client import friendly_errors

log = logging.getLogger(__name__)

# The browser may only do what the app needs. It cannot change the prompts, model or tools.
CLIENT_EVENTS = [
    "response.item.create",
    "response.create",
    "session.thinking.append",
    "session.close",
]
# The browser is sent only the events it uses.
SERVER_EVENTS = [
    {"type": "session.started"},
    {"type": "session.closed"},
    {"type": "session.input_transcript.delta"},
    {"type": "session.output_transcript.delta"},
    {"type": "error"},
    {"type": "response.event", "response_event": "response.output_item.done"},
    {"type": "response.event", "response_event": "response.completed"},
    {"type": "response.event", "response_event": "response.failed"},
]
HISTORY_CHARS = 6000


class LiveBroker:
    """Opens voice and camera sessions, and ends each one at the time limit."""

    def __init__(self, client: AsyncOpenAI, settings: Settings):
        self._client = client
        self._settings = settings
        self._timers: set[asyncio.Task] = set()

    async def start(self, sdp: str, history: list[Turn], language: Language | None = None) -> dict:
        """Pass the browser's offer to OpenAI and return the answer that connects them."""
        with friendly_errors("start a live conversation"):
            created = await self._client.live.create(
                session=self.session_config(history, language),
                transport={"type": "webrtc", "sdp": sdp},
            )
        log.info("live_started session=%s", created.session.id)
        timer = asyncio.create_task(self._end_after_limit(created.session.id))
        self._timers.add(timer)
        timer.add_done_callback(self._timers.discard)
        return {"sdp": created.transport.sdp, "max_seconds": self._settings.live_max_seconds}

    def session_config(self, history: list[Turn], language: Language | None = None) -> dict:
        """The model, prompts, tools and limits for one session."""
        today = long_date(today_in(self._settings.timezone))
        first = f"Today is {today}."
        if language:
            first += f" The member chose {language.value}, so speak {language.value}."
        return {
            "model": self._settings.live_model,
            "instructions": prompts.VOICE,
            "input": [_message("developer", first), *_recent(history)],
            "audio": {"output": {"voice": self._settings.live_voice}},
            "speech_eagerness": "medium",
            "store": False,
            "client": {
                "data_channel": {
                    "allowed_client_events": CLIENT_EVENTS,
                    "allowed_server_events": SERVER_EVENTS,
                }
            },
            "delegation": {
                "type": "responses",
                "acknowledgement_delay_ms": 800,
                "responses": {
                    "model": self._settings.live_backend_model,
                    "instructions": f"{prompts.BACKEND}\nToday is {today}.",
                    "tools": prompts.TOOLS,
                    "tool_choice": "auto",
                    "parallel_tool_calls": False,
                    "reasoning": {"effort": "low"},
                },
            },
        }

    async def _end_after_limit(self, session_id: str) -> None:
        """Close from the server, because a browser timer can be switched off."""
        await asyncio.sleep(self._settings.live_max_seconds)
        try:
            async with self._client.live.sideband.connect(session_id=session_id) as connection:
                await connection.send({"type": "session.close"})
                async with asyncio.timeout(10):
                    async for event in connection:
                        if event.type == "session.closed":
                            break
            log.info("live_limit_reached session=%s", session_id)
        except Exception as error:  # usually the member already hung up
            log.info("live_already_closed session=%s type=%s", session_id, type(error).__name__)

    async def shutdown(self) -> None:
        """Cancel the timers when the server stops."""
        for timer in self._timers:
            timer.cancel()
        await asyncio.gather(*self._timers, return_exceptions=True)


def _message(role: str, text: str) -> dict:
    """One message in the shape the live API expects."""
    # Assistant history uses the output text type, as in the Responses API.
    kind = "output_text" if role == "assistant" else "input_text"
    return {"type": "message", "role": role, "content": [{"type": kind, "text": text}]}


def _recent(history: list[Turn]) -> list[dict]:
    """The newest turns that fit well inside the session's 8,192-token history limit."""
    kept: list[dict] = []
    room = HISTORY_CHARS
    for turn in reversed(history):
        room -= len(turn.text)
        if room < 0:
            break
        kept.append(_message(turn.role, turn.text))
    return kept[::-1]
