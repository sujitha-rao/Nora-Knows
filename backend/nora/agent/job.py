"""One job: what the member asked for, what has been found so far, and what is waiting."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from nora.answers.schemas import Answer, JobKind, Language, MemberLetter, Turn
from nora.appeals import AppealLetter
from nora.appointments import AppointmentCard
from nora.deadlines import DeadlineCard

MAX_MODEL_CALLS = 8  # for the whole job, pauses included


class JobRequest(BaseModel):
    """What the page sends to start a job: the member's words, and nothing a tool would take."""

    model_config = ConfigDict(extra="forbid")
    kind: JobKind
    question: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=12)
    language: Language | None = None
    letter: MemberLetter | None = None


class JobReply(BaseModel):
    """What the member said at a pause. Which draft it is about is known only to the server."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    reply: Literal["yes", "no", "change"]
    words: str = Field(default="", max_length=500)


class JobStep(BaseModel):
    """Something the agent has done. The page has the words for each key."""

    key: Literal["letter", "handbook", "dates", "appointment", "draft", "check"]
    page: int | None = None


class Proposal(BaseModel):
    """What the member must agree to before an appeal is drafted."""

    letter_date: date
    service: str
    reason: str
    keep_services: bool
    someone_else: bool


class JobResult(BaseModel):
    """How far the job got: waiting for the member, or finished."""

    state: Literal["waiting", "done"]
    id: str | None = None  # for the reply, only while waiting
    proposal: Proposal | None = None  # what was asked, or what was agreed to
    answer: Answer | None = None
    appeal: AppealLetter | None = None
    steps: list[JobStep]


@dataclass
class Job:
    """Everything known about a job. It lives in the server's memory and is never sent out whole."""

    kind: JobKind
    question: str
    words: str  # everything the member has written, to check dates against
    language: Language | None
    letter: MemberLetter | None
    today: date
    emit: Callable[[JobStep], None]
    history: list[str] = field(default_factory=list)
    steps: list[JobStep] = field(default_factory=list)
    card: DeadlineCard | None = None
    someone_else: bool = False
    appointment: AppointmentCard | None = None
    proposal: Proposal | None = None
    agreed: Proposal | None = None  # exactly what the member said yes to
    appeal: AppealLetter | None = None
    model_calls: int = 0
    lookups: int = 0
    reply: object = None  # the agent's last message, before it is checked
    checked: object = None  # what the check made of it
    run: object = None  # the graph with its saved place, which goes when the job goes
    place: object = None  # the job's step in the trace

    def did(self, key: str, page: int | None = None) -> None:
        """Record a finished step and show it to the member."""
        done = JobStep(key=key, page=page)
        if done not in self.steps:
            self.steps.append(done)
            self.emit(done)

    def appeal_open(self) -> bool:
        """Is there a denial whose time to appeal has not passed?"""
        return self.card is not None and any(
            d.key == "appeal" and d.status != "passed" for d in self.card.deadlines
        )

    def can_keep_services(self) -> bool:
        """Is there still time to ask for services to go on during the appeal?"""
        return self.card is not None and any(
            d.key == "appeal_keep_services" and d.status != "passed" for d in self.card.deadlines
        )
