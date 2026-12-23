"""Answer a question from the whole handbook, then check the answer before returning it."""

import logging
import time
from datetime import date

from openai import AsyncOpenAI

from nora.answers import prompts
from nora.answers.schemas import (
    Answer,
    Language,
    LetterFacts,
    ModelAnswer,
    Passage,
    Status,
    Turn,
)
from nora.answers.verify import check
from nora.config import Settings
from nora.deadlines import DeadlineCard, DeadlineError, calculate, long_date, today_in
from nora.handbook.models import Handbook
from nora.openai_client import AssistantError, friendly_errors

log = logging.getLogger(__name__)

UNVERIFIED = (
    "I couldn't confirm an answer to that in the handbook, so I won't guess. "
    "Member Services can help at 1-866-329-4701 (TTY: 711)."
)


class AnswerEngine:
    """Asks the model, checks its answer, and gives it one chance to fix mistakes."""

    def __init__(self, client: AsyncOpenAI, handbook: Handbook, settings: Settings):
        self._client = client
        self._handbook = handbook
        self._settings = settings
        self._prefix = {
            "role": "developer",
            "content": [
                {
                    "type": "input_text",
                    "text": prompts.cached_prefix(handbook.as_prompt()),
                    # Everything up to here is identical on every request, so OpenAI reuses it.
                    "prompt_cache_breakpoint": {"mode": "explicit"},
                }
            ],
        }

    async def ask(
        self,
        question: str,
        history: list[Turn],
        passage: Passage | None = None,
        language: Language | None = None,
    ) -> Answer:
        """Return a checked answer, or say plainly that none could be confirmed."""
        today = today_in(self._settings.timezone)
        conversation = [
            self._prefix,
            {"role": "developer", "content": f"Today is {long_date(today)}."},
            *({"role": turn.role, "content": turn.text} for turn in history),
            *prompts.reply_in(language),
            {"role": "user", "content": prompts.with_passage(question, passage)},
        ]
        draft = await self._draft(conversation)
        citations, problems = check(draft, self._handbook)
        if problems:
            # Show the model exactly what failed and let it try once more.
            log.warning("answer_retry problems=%d", len(problems))
            conversation += [
                {"role": "assistant", "content": draft.model_dump_json()},
                {"role": "developer", "content": prompts.fix_request(problems)},
            ]
            draft = await self._draft(conversation)
            citations, problems = check(draft, self._handbook)
        # Advice to call 911 is always shown, even if a quote with it could not be confirmed.
        if problems and draft.status != Status.EMERGENCY:
            log.error("answer_rejected problems=%d", len(problems))
            return Answer(
                status=Status.NOT_IN_HANDBOOK, answer=UNVERIFIED, citations=[], verified=False
            )

        card, date_problem = _deadline_card(draft.letter, today)
        return Answer(
            status=Status.NEEDS_DETAIL if date_problem else draft.status,
            answer=date_problem or draft.answer,
            language="en" if date_problem else draft.language,
            citations=citations,
            verified=not problems,
            deadlines=card,
            follow_ups=draft.follow_ups[:3],
        )

    async def _draft(self, conversation: list[dict]) -> ModelAnswer:
        """Make one call to the model. The reply always has the shape of ModelAnswer."""
        started = time.perf_counter()
        with friendly_errors("answer questions"):
            response = await self._client.responses.parse(
                model=self._settings.answer_model,
                input=conversation,
                text_format=ModelAnswer,
                reasoning={"effort": self._settings.reasoning_effort},
                text={"verbosity": "low"},
                max_output_tokens=self._settings.max_output_tokens,
                prompt_cache_options={"mode": "explicit"},
                store=False,  # OpenAI keeps no copy of the conversation
            )
        usage = response.usage
        if usage:
            log.info(
                "answer_drafted ms=%d input=%d cached=%d output=%d",
                (time.perf_counter() - started) * 1000,
                usage.input_tokens,
                usage.input_tokens_details.cached_tokens,
                usage.output_tokens,
            )
        if response.output_parsed is None:
            log.error("answer_empty status=%s", response.status)
            raise AssistantError("Nora could not finish that answer. Please rephrase it.")
        return response.output_parsed


def _deadline_card(
    letter: LetterFacts | None, today: date
) -> tuple[DeadlineCard | None, str | None]:
    """Due dates for the member's letter, or a message about what is wrong with its date."""
    if letter is None:
        return None, None
    try:
        letter_date = date.fromisoformat(letter.letter_date)
        return calculate(letter.letter_type, letter_date, today, letter.waiver_services), None
    except DeadlineError as error:
        return None, str(error)
    except ValueError:
        return None, "I couldn't read that date. What date is printed on the letter?"
