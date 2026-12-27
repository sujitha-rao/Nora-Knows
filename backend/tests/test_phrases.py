"""Every fixed sentence the server can send must be in the page's list, so it gets translated."""

import json

import pytest
from nora import appointments, headsups, websearch
from nora.agent import model, runner
from nora.answers.support import ONLY_QUOTES
from nora.config import ROOT
from nora.documents import engine as documents
from nora.documents import limits
from nora.letters.reader import NOT_A_LETTER, UNREAD
from nora.spending import SHARE_REACHED

SENTENCES = [
    ONLY_QUOTES,
    *(rule.text for rule in headsups.RULES),
    *(rule.title for rule in appointments.RULES),
    *(rule.note for rule in appointments.RULES if rule.note),
    headsups.RIDE_BY,
    headsups.RIDE_TODAY,
    headsups.RIDE_LATE,
    headsups.BABY_BY,
    headsups.BABY_LATE,
    headsups.BABY_TITLE,
    appointments.PAST,
    appointments.TOO_FAR,
    model.TOO_MANY_STEPS,
    runner.GONE,
    runner.STUCK,
    websearch.GONE,
    websearch.NUMBERS,
    websearch.NAMES,
    websearch.HEALTH,
    websearch.APPEALS,
    websearch.LENGTH,
    *limits.MESSAGES.values(),
    limits.TOO_BIG,
    limits.BUSY,
    limits.GONE,
    limits.NOT_ALLOWED,
    limits.SWITCHED_OFF,
    NOT_A_LETTER,
    UNREAD,
    SHARE_REACHED,
    documents.UNVERIFIED,
    documents.ONLY_QUOTES,
    "Nora could not do that job just now. Please try again.",
    "Nora could not check the websites just now. Please try again.",
]


@pytest.mark.parametrize("sentence", SENTENCES)
def test_the_page_has_every_sentence(sentence):
    """Run scripts/translate.py after adding one."""
    phrases = json.loads((ROOT / "frontend" / "src" / "lib" / "phrases.json").read_text())
    assert sentence in phrases


def test_the_page_knows_every_kind_of_date():
    """Saved dates hold only the kind, so the page keeps its own words for each."""
    page = (ROOT / "frontend" / "src" / "lib" / "saved.ts").read_text()
    from nora.deadlines import RULES

    for rule in [*RULES, *appointments.RULES]:
        assert f'{rule.key}: "{rule.title}"' in page, rule.key
    assert f'add_baby: "{headsups.BABY_TITLE}"' in page
