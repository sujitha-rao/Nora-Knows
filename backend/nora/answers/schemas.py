"""What the model must return, and what the API sends to the browser."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from nora.deadlines import DeadlineCard, LetterType


class Status(StrEnum):
    """How an answer turned out. The page styles each one differently."""

    ANSWERED = "answered"
    NOT_IN_HANDBOOK = "not_in_handbook"
    NEEDS_DETAIL = "needs_detail"
    EMERGENCY = "emergency"


class Language(StrEnum):
    """Languages a member can choose. Keep in step with frontend/src/lib/languages.ts."""

    ENGLISH = "English"
    SPANISH = "Spanish"
    POLISH = "Polish"
    CHINESE = "Chinese"
    KOREAN = "Korean"
    TAGALOG = "Tagalog"
    ARABIC = "Arabic"
    RUSSIAN = "Russian"
    GUJARATI = "Gujarati"
    URDU = "Urdu"
    VIETNAMESE = "Vietnamese"
    ITALIAN = "Italian"
    HINDI = "Hindi"
    FRENCH = "French"
    UKRAINIAN = "Ukrainian"


class Turn(BaseModel):
    """One earlier message in the conversation."""

    role: Literal["user", "assistant"]
    text: str = Field(max_length=4000)


class Passage(BaseModel):
    """Words the member highlighted on a handbook page."""

    page: int | None = Field(default=None, ge=1, le=999)
    text: str = Field(min_length=1, max_length=2000)


class AskRequest(BaseModel):
    """A question, with what was said before and any highlighted words."""

    # Refuse fields we don't know. Ignoring one could mean answering the wrong question.
    model_config = ConfigDict(extra="forbid")
    passage: Passage | None = None
    language: Language | None = None  # None means the language the member writes in
    question: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=12)


# --- Model output. Strict schemas need every field present and no extras. ---


class ModelCitation(BaseModel):
    """A quote the model says supports its answer. Not trusted until it is checked."""

    model_config = ConfigDict(extra="forbid")
    page: int = Field(description="Printed page number from the page tag")
    quote: str = Field(description="One or two sentences copied exactly from that page")


class LetterFacts(BaseModel):
    """The facts the code needs to work out due dates."""

    model_config = ConfigDict(extra="forbid")
    letter_type: LetterType
    letter_date: str = Field(description="Date printed on the member's letter, YYYY-MM-DD")
    waiver_services: bool


class ModelAnswer(BaseModel):
    """The model's whole reply, before it is checked."""

    model_config = ConfigDict(extra="forbid")
    status: Status
    answer: str
    language: str = Field(
        description="Two-letter code of the language `answer` is in, such as en or es"
    )
    citations: list[ModelCitation]
    letter: LetterFacts | None = Field(
        description="Set only when the member has given the date on a letter they received"
    )
    follow_ups: list[str] = Field(description="Up to three short questions the member may ask next")


# --- API output ---


class Citation(BaseModel):
    """A quote that was found in the handbook, with its true page."""

    page: int
    pdf_page: int
    section: str
    quote: str


class Answer(BaseModel):
    """A checked answer, ready to show."""

    status: Status
    answer: str
    language: str = "en"  # lets the page read it aloud in the right voice
    citations: list[Citation]
    verified: bool
    deadlines: DeadlineCard | None = None
    follow_ups: list[str] = []
