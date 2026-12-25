"""Start live sessions for the browser without ever giving it the API key."""

import asyncio
import logging

from openai import AsyncOpenAI

from nora.answers.engine import known_card
from nora.answers.prompts import about_letter
from nora.answers.schemas import Language, MemberLetter, Turn
from nora.config import Settings
from nora.deadlines import long_date, today_in
from nora.live import prompts
from nora.openai_client import friendly_errors
from nora.spending import Budget
from nora.tracing import step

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

    def __init__(self, client: AsyncOpenAI, settings: Settings, budget: Budget | None = None):
        """Keep the client and settings, and a timer for each call that is open."""
        self._client = client
        self._settings = settings
        self._budget = budget
        self._timers: dict[str, asyncio.Task] = {}  # one per session we started

    async def start(
        self,
        sdp: str,
        history: list[Turn],
        language: Language | None = None,
        letter: MemberLetter | None = None,
    ) -> dict:
        """Pass the browser's offer to OpenAI and return the answer that connects them."""
        if self._budget:
            self._budget.check()
        with (
            step("Start a voice call", "CHAIN") as trace,
            friendly_errors("start a live conversation"),
        ):
            trace.note(
                history_turns=len(history), language=language.value if language else "automatic"
            )
            async with asyncio.timeout(self._settings.openai_timeout_s):
                created = await self._client.live.create(
                    session=self.session_config(history, language, letter),
                    transport={"type": "webrtc", "sdp": sdp},
                )
        if self._budget:
            self._budget.add_call()
        session_id = created.session.id
        log.info("live_started session=%s", session_id)
        timer = asyncio.create_task(self._end_after(session_id, self._settings.live_max_seconds))
        self._timers[session_id] = timer
        timer.add_done_callback(lambda _: self._timers.pop(session_id, None))
        return {
            "id": session_id,
            "sdp": created.transport.sdp,
            "max_seconds": self._settings.live_max_seconds,
        }

    async def end(self, session_id: str) -> None:
        """Close a call the member gave up on before it connected. Only for calls we started."""
        timer = self._timers.get(session_id)
        if timer:
            timer.cancel()
            await self._end_after(session_id, 0)

    def session_config(
        self,
        history: list[Turn],
        language: Language | None = None,
        letter: MemberLetter | None = None,
    ) -> dict:
        """The model, prompts, tools and limits for one session."""
        now = today_in(self._settings.timezone)
        today = long_date(now)
        about = about_letter(letter, known_card(letter, now))
        first = f"Today is {today}."
        if language:
            first += f" The member chose {language.value}, so speak {language.value}."
        return {
            "model": self._settings.live_model,
            "instructions": prompts.VOICE,
            "input": [
                _message("developer", first),
                *_recent(history),
                *([_message("user", about)] if about else []),
            ],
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

    async def _end_after(self, session_id: str, seconds: float) -> None:
        """Close from the server, because a browser timer can be switched off."""
        await asyncio.sleep(seconds)
        try:
            async with self._client.live.sideband.connect(session_id=session_id) as connection:
                await connection.send({"type": "session.close"})
                async with asyncio.timeout(10):
                    async for event in connection:
                        if event.type == "session.closed":
                            break
            log.info("live_closed_by_server session=%s", session_id)
        except Exception as error:  # usually the member already hung up
            log.info("live_already_closed session=%s type=%s", session_id, type(error).__name__)

    async def shutdown(self) -> None:
        """Cancel the timers when the server stops."""
        timers = list(self._timers.values())
        for timer in timers:
            timer.cancel()
        await asyncio.gather(*timers, return_exceptions=True)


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
