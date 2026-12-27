"""What the model must return, and what the API sends to the browser."""

from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from nora.appointments import AppointmentCard
from nora.deadlines import DeadlineCard, LetterType
from nora.handbook.models import Box, ChartRow
from nora.headsups import KEYS, HeadsUp, MemberEvent


class Status(StrEnum):
    """How an answer turned out. The page styles each one differently."""

    ANSWERED = "answered"
    FROM_LETTER = "from_letter"  # from the member's own letter, not the handbook
    CHAT = "chat"  # a greeting or thanks, with nothing to look up
    NOT_IN_HANDBOOK = "not_in_handbook"
    NEEDS_DETAIL = "needs_detail"
    EMERGENCY = "emergency"


class JobKind(StrEnum):
    """Work that takes several steps, which the agent does. Everything else is one answer."""

    APPEAL = "appeal"
    APPOINTMENT = "appointment"


class Support(StrEnum):
    """Was each sentence compared with its quote, and what is shown if it couldn't be?"""

    CHECKED = "checked"  # also when there was nothing to compare
    UNCHECKED = "unchecked"  # shown with a notice, because nothing in it is risky
    QUOTES_ONLY = "quotes_only"  # the handbook's own words replaced the answer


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


# The short code of each, as the page uses.
CODES = {
    Language.ENGLISH: "en",
    Language.SPANISH: "es",
    Language.POLISH: "pl",
    Language.CHINESE: "zh",
    Language.KOREAN: "ko",
    Language.TAGALOG: "tl",
    Language.ARABIC: "ar",
    Language.RUSSIAN: "ru",
    Language.GUJARATI: "gu",
    Language.URDU: "ur",
    Language.VIETNAMESE: "vi",
    Language.ITALIAN: "it",
    Language.HINDI: "hi",
    Language.FRENCH: "fr",
    Language.UKRAINIAN: "uk",
}


class Turn(BaseModel):
    """One earlier message in the conversation."""

    role: Literal["user", "assistant"]
    text: str = Field(max_length=4000)


class Passage(BaseModel):
    """Words the member highlighted on a handbook page."""

    page: int | None = Field(default=None, ge=1, le=999)
    text: str = Field(min_length=1, max_length=2000)


class MemberLetter(BaseModel):
    """The letter the conversation is about, as it stands now. The page keeps it up to date."""

    model_config = ConfigDict(extra="forbid")
    letter_type: LetterType | None = None
    letter_date: date | None = None  # as corrected by the member, if they changed it
    waiver_services: bool = False
    favorable: bool | None = None  # True when the member got what they asked for
    reading: str = Field(default="", max_length=1500)  # what was read from the last photo
    someone_else: bool = False  # the only letter so far is a relative's, not the member's own


class AskRequest(BaseModel):
    """A question, with what was said before and any highlighted words."""

    # Refuse fields we don't know. Ignoring one could mean answering the wrong question.
    model_config = ConfigDict(extra="forbid")
    passage: Passage | None = None
    letter: MemberLetter | None = None
    language: Language | None = None  # None means the language the member writes in
    question: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=12)
    # Heads-ups already shown in this conversation, so none is repeated.
    heads_ups_shown: list[Literal[*sorted(KEYS)]] = Field(default_factory=list, max_length=40)


# --- Model output. Strict schemas need every field present and no extras. ---


class ModelCitation(BaseModel):
    """A quote the model says supports its answer. Not trusted until it is checked."""

    model_config = ConfigDict(extra="forbid")
    page: int = Field(description="Page number from the page tag")
    quote: str = Field(description="At most 30 words copied exactly from that page")
    ages: list[int] = Field(
        description="Only for a quote from the charts on pages 23 and 24: the ages in the answer "
        "that this quote covers, in that chart's unit (months on 23, years on 24). Otherwise empty"
    )


class LetterFacts(BaseModel):
    """The facts the code needs to work out due dates."""

    model_config = ConfigDict(extra="forbid")
    letter_type: LetterType
    letter_date: str = Field(
        description="YYYY-MM-DD. The date printed on the letter. For a hearing_dismissal_notice, "
        "the date the member received it instead"
    )
    date_is_stated: bool = Field(
        description="True only if the member, or the member_letter block, gave the month and day. "
        "False if you worked it out from words such as yesterday or last Tuesday"
    )
    waiver_services: bool
    someone_else: bool = Field(
        description="True if this letter was sent to another person, such as a husband or a child"
    )


class ModelAnswer(BaseModel):
    """The model's whole reply, before it is checked."""

    model_config = ConfigDict(extra="forbid")
    status: Status
    citations: list[ModelCitation]
    answer: str = Field(description="With markers such as [1] for the first citation")
    language: str = Field(
        description="Two-letter code of the language `answer` is in, such as en or es"
    )
    letter: LetterFacts | None = Field(
        description="Set only when the member has given the date on a letter they received"
    )
    event: MemberEvent | None = Field(description="What the member said is happening, if anything")
    job: JobKind | None = Field(description="Set only when they ask you to do the whole job")
    web_query: str | None = Field(
        description="Only with not_in_handbook: 3 to 8 general English words to search for. "
        "Otherwise null"
    )
    may_keep_service: bool = Field(
        description="True when the member's latest message says that a service was denied, reduced "
        "or stopped, and asks what they can do or how to fight it. False for a denied claim or "
        "bill, for something they never had before, for a question about one detail such as an "
        "address, if they won, if the 10 days have passed, or if an earlier answer already said it"
    )
    follow_ups: list[str] = Field(description="Up to three short questions the member may ask next")


# --- API output ---


class Citation(BaseModel):
    """A quote that was found in the handbook, with its true page."""

    page: int | None  # None on the two covers, which have no printed number
    pdf_page: int
    section: str
    quote: str
    from_chart: bool = False  # the quote is our transcript of a picture
    rows: list[ChartRow] = []  # the rows of that chart the answer is about
    picture: Box | None = None  # where a picture is, when the quote was read from one on the page
    boxes: list[Box] = []  # the lines of a scanned page that hold the quote


class WebOffer(BaseModel):
    """An offer to check official websites. Nothing is searched until the member agrees."""

    id: str
    query: str  # shown to the member, who can change it


class Answer(BaseModel):
    """A checked answer, ready to show."""

    status: Status
    answer: str  # [1] marks what the first citation supports, and so on
    language: str = "en"  # lets the page read it aloud in the right voice
    citations: list[Citation]
    verified: bool
    support: Support = Support.CHECKED
    pages_read: int | None = None  # only for a PDF too long to be read whole
    pages_in_all: int | None = None
    deadlines: DeadlineCard | None = None
    about_someone_else: bool = False  # the due dates are for another person's letter
    follow_ups: list[str] = []
    heads_up: HeadsUp | None = None  # something useful they did not ask about
    appointment: AppointmentCard | None = None  # dates around an appointment
    job: JobKind | None = None  # the page now starts this job, and shows no answer yet
    web: WebOffer | None = None
