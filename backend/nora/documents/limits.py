"""What an uploaded PDF may be, and what is said when it can't be used."""

from dataclasses import dataclass

NOT_A_PDF = "That file isn't a PDF. Please choose a PDF."
LOCKED = "This PDF is locked with a password. Please upload a copy that opens without one."
DAMAGED = "I couldn't open this PDF. It may be damaged. Please try saving it again."
NO_WORDS = "I couldn't find any words in this PDF. Its pages may be blank, too pale or only photos."
TOO_MANY_SCANS = "This PDF has {pages} scanned pages. I can read up to {n} of those."
NO_KEY = (
    "Scanned pages can't be read without an OpenAI key. Add OPENAI_API_KEY to the .env file, then "
    "restart."
)
GARBLED = "The words in this PDF are stored as codes I can't read, so I couldn't check any quote."
TOO_SLOW = "This PDF takes too long to read. Please try a shorter or simpler one."
TOO_BIG = "That file is too large. Please use a PDF of up to {n} MB."
TOO_MANY_PAGES = "This PDF has {pages} pages. I can read up to {n}."
TOO_LONG = (
    "This PDF has more text than I can read at once. Please try a shorter one, or part of it."
)
BUSY = "I'm reading other PDFs right now. Please try again in a moment."
GONE = "I no longer have this PDF. Please upload it again."
NOT_ALLOWED = "Uploading isn't available on the demo account. Please sign in with your own."
SWITCHED_OFF = "Uploading PDFs is switched off on this copy of Nora."

MESSAGES = {
    "not_a_pdf": NOT_A_PDF,
    "locked": LOCKED,
    "damaged": DAMAGED,
    "no_words": NO_WORDS,
    "too_many_scans": TOO_MANY_SCANS,
    "garbled": GARBLED,
    "too_slow": TOO_SLOW,
    "too_many_pages": TOO_MANY_PAGES,
    "too_long": TOO_LONG,
}


@dataclass(frozen=True)
class Limits:
    """How much of a PDF is read."""

    pages: int
    characters: int
    seconds: float  # without finishing a page
    scans: int = 0  # pages read from a drawing, which cost the most
    all_seconds: float = 120  # for the whole PDF, however steadily it goes


class Refused(RuntimeError):
    """A PDF that can't be used. The message is safe to show, and `reason` is safe to log."""

    def __init__(self, reason: str, **values: int):
        """Fill in the numbers of a message that has any."""
        super().__init__(MESSAGES[reason].format(**values))
        self.reason = reason
