"""Check a model's answer against the handbook before anyone sees it."""

import re

from nora.answers.schemas import Citation, ModelAnswer, Status
from nora.handbook.models import Handbook

_PHONE = re.compile(r"(?<![\w-])(?:1[-. ])?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}(?!\d)")
_MONEY = re.compile(r"\$\s?\d+(?:,\d{3})*(?:\.\d{2})?")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _digits(phone: str) -> str:
    """The last ten digits, so a number matches however it is written."""
    return re.sub(r"\D", "", phone)[-10:]


def _amount(money: str) -> str:
    """A dollar amount without its sign and commas."""
    return money.replace("$", "").replace(",", "").strip()


def unsupported_details(text: str, handbook: Handbook) -> list[str]:
    """Phone numbers, amounts and emails that appear nowhere in the handbook."""
    source = handbook.normalized
    phones = {_digits(p) for p in _PHONE.findall(source)}
    money = {_amount(m) for m in _MONEY.findall(source)}
    found = [p for p in _PHONE.findall(text) if _digits(p) not in phones]
    found += [m for m in _MONEY.findall(text) if _amount(m) not in money]
    found += [e for e in _EMAIL.findall(text) if e.lower() not in source]
    return found


def check(draft: ModelAnswer, handbook: Handbook) -> tuple[list[Citation], list[str]]:
    """Return the citations that hold up, with corrected pages, and a list of problems."""
    citations: list[Citation] = []
    problems: list[str] = []
    # Find each quote. The page the model named is only a hint.
    for cited in draft.citations:
        page = handbook.find_quote(cited.quote, near=cited.page)
        if page is None:
            problems.append(f'This quote is not in the handbook: "{cited.quote}"')
            continue
        citation = Citation(
            page=page.printed_page, pdf_page=page.pdf_page, section=page.section, quote=cited.quote
        )
        if citation not in citations:
            citations.append(citation)
    # Then look for invented phone numbers, amounts and emails in the answer itself.
    problems += [
        f"This detail is not in the handbook: {detail}"
        for detail in unsupported_details(draft.answer, handbook)
    ]
    if draft.status == Status.ANSWERED and not citations:
        problems.append("An answered question needs at least one exact quote.")
    return citations, problems
