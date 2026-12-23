"""What the model must return, and what the API sends to the browser."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from nora.deadlines import DeadlineCard, LetterType


class Status(StrEnum):
    ANSWERED = "answered"
    NOT_IN_HANDBOOK = "not_in_handbook"
    NEEDS_DETAIL = "needs_detail"
    EMERGENCY = "emergency"


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=4000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=12)


# --- Model output. Strict schemas need every field present and no extras. ---


class ModelCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(description="Printed page number from the page tag")
    quote: str = Field(description="One or two sentences copied exactly from that page")


class LetterFacts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    letter_type: LetterType
    letter_date: str = Field(description="Date printed on the member's letter, YYYY-MM-DD")
    waiver_services: bool


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Status
    answer: str
    citations: list[ModelCitation]
    letter: LetterFacts | None = Field(
        description="Set only when the member has given the date on a letter they received"
    )
    follow_ups: list[str] = Field(description="Up to three short questions the member may ask next")


# --- API output ---


class Citation(BaseModel):
    page: int
    pdf_page: int
    section: str
    quote: str


class Answer(BaseModel):
    status: Status
    answer: str
    citations: list[Citation]
    verified: bool
    deadlines: DeadlineCard | None = None
    follow_ups: list[str] = []
