"""Check a model's answer against the handbook before anyone sees it."""

import re
from dataclasses import dataclass
from decimal import Decimal

from nora.answers.keeping import with_offer, with_warning
from nora.answers.quotes import MAX_QUOTE_WORDS, complete
from nora.answers.schemas import Citation, ModelAnswer, ModelCitation, Status
from nora.handbook.models import ChartRow, Handbook, Page, normalize

_PHONE = re.compile(r"(?<![\w-])(?:1[-. ])?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}(?!\d)")
_MONEY = re.compile(r"\$\s?(\d+(?:,\d{3})*(?:\.\d{1,2})?)")
# Amounts written out, such as "60 dollars" or "60 dólares", in the languages Nora answers in.
_MONEY_WORDS = re.compile(
    r"(?<![\d.,])(\d+(?:,\d{3})*(?:\.\d{1,2})?)\s*"
    r"(?:dollar|d[oó]lar|доллар|долар|美元|달러|đô|दॉलर|डॉलर|ડૉલર|ડોલર|دولار|ڈالر)",
    re.I,
)
_NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_MONTH_DAY = re.compile(_MONTH + r"\s+(\d{1,2})(?!\d)", re.I)
_DAY_MONTH = re.compile(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH, re.I)
_SLASHED = re.compile(r"(?<!\d)(\d{1,2})[/-](\d{1,2})(?!\d)")
# Only full month names count as dates in an answer, so "may 30" in a sentence is not one.
_FULL_DATE = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2}\b"
)
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MARKER = re.compile(r"\s*[\[【](\d{1,2})[\]】]")
_GROUPED = re.compile(r"[\[【](\d{1,2}(?:\s*[,;]\s*\d{1,2})+)[\]】]")

# Small numbers as members write them, in English and Spanish.
COUNTS = {
    **dict.fromkeys(["two", "both", "twins", "couple", "dos", "gemelos", "gemelas"], 2),
    **dict.fromkeys(["three", "triplets", "tres"], 3),
    **dict.fromkeys(["four", "cuatro"], 4),
    **dict.fromkeys(["five", "cinco"], 5),
    **dict.fromkeys(["six", "seis"], 6),
    **dict.fromkeys(["seven", "siete"], 7),
    **dict.fromkeys(["eight", "ocho"], 8),
}

# "Me and my 2 kids" is three people, not two.
_AND_ME = re.compile(r"\b(?:and (?:me|i|myself)|(?:me|myself|i) and)\b", re.I)

MAX_CHAT_WORDS = 45


@dataclass(frozen=True)
class Known:
    """What besides the handbook may back up a detail."""

    member: str = ""  # what the member wrote
    letter: str = ""  # what was read from their letter
    dates: str = ""  # dates worked out by our own code
    add_quoted: bool = False  # may two quoted amounts be added, such as rent and a late fee?
    too_late_to_keep: bool = False  # the 10 days to keep a service have passed

    @property
    def facts(self) -> str:
        """All of it, for the model that compares each sentence with its quote."""
        return f"{self.member}\n{self.letter}\n{self.dates}"


def without_markers(text: str) -> str:
    """The answer as it is read aloud or copied, without [1] and the like."""
    return _MARKER.sub("", _GROUPED.sub("", text))


def _digits(phone: str) -> str:
    """The last ten digits, so a number matches however it is written."""
    return re.sub(r"\D", "", phone)[-10:]


def _number(text: str) -> Decimal:
    """A number without its commas, so 80 and 80.00 are the same amount."""
    return Decimal(text.replace(",", ""))


def dates_in(text: str) -> set[tuple[int, int]]:
    """Every month and day written in the text, in the usual American ways."""
    found = {(_MONTHS.index(m[:3].lower()) + 1, int(d)) for m, d in _MONTH_DAY.findall(text)}
    found |= {(_MONTHS.index(m[:3].lower()) + 1, int(d)) for d, m in _DAY_MONTH.findall(text)}
    return found | {(int(m), int(d)) for m, d in _SLASHED.findall(text)}


def _amounts_in(text: str) -> list[str]:
    """Every amount of money in the text, as "$60" or as "60 dollars", without the sign or word."""
    return _MONEY.findall(text) + _MONEY_WORDS.findall(text)


def _people(words: str) -> set[Decimal]:
    """How many things or people the member may mean, from 2 to 12."""
    counts = {n for n in map(_number, _NUMBER.findall(words)) if n in range(2, 13)}
    counts |= {Decimal(COUNTS[w]) for w in re.findall(r"\w+", words.lower()) if w in COUNTS}
    if _AND_ME.search(words):
        counts |= {n + 1 for n in counts} | {Decimal(2)}
    return counts


def _shares(words: str, quoted: set[Decimal], counts: set[Decimal]) -> set[Decimal]:
    """What is left to pay in all, after an allowance is taken off each price the member gave.

    Three pairs of $120 glasses with $100 off each leave 3 x $20. A $110 pair and a $150 pair leave
    $10 and $50.
    """
    # Prices are often typed without a sign, so any number may be one. A sum of several prices
    # uses only the marked ones, because the rest can be ages or dates.
    prices = {_number(m) for m in _NUMBER.findall(words)}
    marked = [_number(m) for m in _amounts_in(words)]
    found: set[Decimal] = set()
    for allowance in quoted:
        found |= {(p - allowance) * n for p in prices if p > allowance for n in counts}
        found.add(sum((max(p - allowance, Decimal(0)) for p in marked), Decimal(0)))
    return found


def _known_amounts(handbook: Handbook, known: Known, quotes: list[str]) -> set[Decimal]:
    """Amounts an answer may use, including simple sums that code can confirm.

    A sum must start from a number the member gave, and use only that and a quoted amount. There are
    two exceptions: a quoted monthly amount for a whole year, and, in a PDF of the member's own, two
    quoted amounts added together.
    """
    printed = {_number(m) for m in _amounts_in(handbook.normalized + " " + known.letter)}
    theirs = {_number(m) for m in _NUMBER.findall(known.member)}
    quoted = {_number(m) for quote in quotes for m in _amounts_in(quote)}
    sums = {total for a in theirs for b in theirs | quoted for total in (a + b, abs(a - b))}
    people = _people(known.member)
    counts = people | {Decimal(12)}
    totals = {amount * n * year for amount in quoted for n in counts for year in (1, 12)}
    sums |= {price * n for price in theirs for n in people}  # "3 x $120 is $360" on the way there
    if known.add_quoted:
        sums |= {a + b for a in quoted for b in quoted if a != b}
    return printed | theirs | sums | totals | _shares(known.member, quoted, people)


def unsupported_details(
    text: str, handbook: Handbook, known: Known | None = None, quotes: list[str] | None = None
) -> list[str]:
    """Phone numbers, amounts, emails and dates that nothing we know of backs up."""
    known = known or Known()
    source = f"{handbook.normalized} {normalize(known.letter)}"
    phones = {_digits(p) for p in _PHONE.findall(source)}
    amounts = _known_amounts(handbook, known, quotes or [])
    dates = dates_in(" ".join((source, known.member, known.dates)))
    found = [p for p in _PHONE.findall(text) if _digits(p) not in phones]
    found += [f"${m}" for m in _amounts_in(text) if _number(m) not in amounts]
    found += [e for e in _EMAIL.findall(text) if e.lower() not in source]
    found += [d for d in _FULL_DATE.findall(text) if not dates_in(d) <= dates]
    return found


def too_long(draft: ModelAnswer) -> list[str]:
    """Quotes that would bury the part that matters. Worth a second try, but not a refusal."""
    return [
        f'Quote only the part that matters, in at most 30 words, instead of: "{c.quote}"'
        for c in draft.citations
        if len(c.quote.split()) > MAX_QUOTE_WORDS
    ]


def shorten(quote: str) -> str:
    """Cut a quote that is still too long, at the end of a sentence if there is one."""
    words = quote.split()
    if len(words) <= MAX_QUOTE_WORDS:
        return quote
    cut = " ".join(words[:MAX_QUOTE_WORDS])
    sentence = re.match(r".*[.?!](?=\s|$)", cut, re.S)
    return sentence[0] if sentence and len(sentence[0]) > 30 else cut


def _rows(cited: ModelCitation, page: Page, words: str) -> list[ChartRow]:
    """The chart rows a citation is about. An age nobody mentioned could mark the wrong row."""
    mentioned = {int(n) for n in re.findall(r"\d{1,2}", f"{words} {cited.quote}")}
    wanted = set(cited.ages) & mentioned
    return [row for row in page.rows if row.age in wanted]


def _number_citations(
    answer: str, citations: list[Citation], position: dict[int, int]
) -> tuple[str, list[Citation]]:
    """Renumber the markers in reading order, and put the citations in the same order.

    `position` turns the model's number for a quote into its place in `citations`.
    """
    order: list[int] = []

    def renumber(match: re.Match) -> str:
        """The new number of one marker, or nothing if it has no quote."""
        at = position.get(int(match[1]))
        if at is None:
            return ""  # it points at nothing
        if at not in order:
            order.append(at)
        return f"[{order.index(at) + 1}]"

    split = _GROUPED.sub(lambda m: "".join(f"[{n}]" for n in re.findall(r"\d+", m[1])), answer)
    text = _MARKER.sub(renumber, split).rstrip()
    # A quote with no marker supports the answer as a whole, so it goes at the end.
    for at in range(len(citations)):
        if at not in order:
            order.append(at)
            text += f"[{len(order)}]"
    text = re.sub(r"(\[\d+\])\1+", r"\1", text)
    return text, [citations[at] for at in order]


def whole_quotes(citations: list[Citation], handbook: Handbook) -> list[Citation]:
    """The same citations, with every quote that was cut short carried on to its end."""
    pages = {page.pdf_page: page for page in handbook.pages}
    return [
        one.model_copy(
            update={
                "quote": complete(
                    one.quote,
                    pages[one.pdf_page],
                    [c.quote for c in citations if c is not one and c.pdf_page == one.pdf_page],
                )
            }
        )
        for one in citations
    ]


def compare(
    draft: ModelAnswer, handbook: Handbook, known: Known, name: str = "handbook"
) -> tuple[str, list[Citation], list[str]]:
    """Look for every quote and detail of a draft in a document.

    Returns the numbered answer, the citations as the model cut them, and a list of problems. This
    part holds for any document. What only the handbook needs is in `check`.
    """
    plain = without_markers(draft.answer)
    citations: list[Citation] = []
    problems: list[str] = []
    position: dict[int, int] = {}
    # Find each quote. The page the model named is only a hint.
    for number, cited in enumerate(draft.citations, start=1):
        page = handbook.find_quote(cited.quote, near=cited.page)
        if page is None:
            problems.append(f'This quote is not in the {name}: "{cited.quote}"')
            continue
        picture = page.picture_with(cited.quote)
        citation = Citation(
            page=page.printed_page,
            pdf_page=page.pdf_page,
            section=page.section,
            quote=shorten(cited.quote),
            from_chart=page.from_image or picture is not None,
            rows=_rows(cited, page, f"{known.member} {plain}"),
            picture=picture.as_box() if picture else None,
            boxes=page.boxes_of(shorten(cited.quote)),
        )
        if citation not in citations:
            citations.append(citation)
        position[number] = citations.index(citation)
    # Then look for invented phone numbers, amounts, emails and dates in the answer itself.
    problems += [
        f"Nothing in the {name} or the conversation backs this up: {detail}"
        for detail in unsupported_details(plain, handbook, known, [c.quote for c in citations])
    ]
    if draft.status == Status.ANSWERED and not citations:
        problems.append("An answered question needs at least one exact quote.")
    if draft.status == Status.FROM_LETTER and not known.letter:
        problems.append("No letter has been read in this conversation, so from_letter is wrong.")
    if draft.status == Status.CHAT:
        # These need no quote, so they must not become a way to state facts without one.
        citations, position = [], {}
        if len(plain.split()) > MAX_CHAT_WORDS:
            problems.append("chat is only for a short greeting or thanks. Use another status.")
    answer, quoted = _number_citations(draft.answer, citations, position)
    return answer, quoted, problems


def check(
    draft: ModelAnswer, handbook: Handbook, known: Known | None = None
) -> tuple[str, list[Citation], list[str]]:
    """Return the numbered answer, the citations that hold up, and a list of problems."""
    known = known or Known()
    answer, quoted, problems = compare(draft, handbook, known)
    if draft.status == Status.ANSWERED and draft.may_keep_service and not known.too_late_to_keep:
        answer, quoted = with_offer(answer, quoted, draft.language, handbook)
    shown = whole_quotes(quoted, handbook)
    if draft.status not in (Status.EMERGENCY, Status.CHAT) and not known.too_late_to_keep:
        answer, shown = with_warning(answer, quoted, shown, draft.language, handbook)
    return answer, shown, problems
