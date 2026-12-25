"""Did the member really give a date, or did a model work it out from "last Tuesday"?"""

import re
from datetime import date

from nora.answers.verify import dates_in

# Words that point to a day without naming its date.
_VAGUE = re.compile(
    r"\b(today|tomorrow|yesterday|(mon|tues|wednes|thurs|fri|satur|sun)days?"
    r"|(next|last|this|coming|past) (week|month|mon|tue|wed|thu|fri|sat|sun)\w*"
    r"|(days?|weeks?|months?) ago|in (a|\w+) (days?|weeks?))\b",
    re.I,
)
_MONTH = re.compile(
    r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b",
    re.I,
)


def is_stated(day: date, words: str, claimed: bool) -> bool:
    """Trust a date only if its month and day are in the member's words.

    Dates in other languages can't be read here, so then the model's own claim counts. That needs
    at least a number or a month in the words, and none that point to a day without naming it.
    """
    found = dates_in(words)
    if found:
        return (day.month, day.day) in found
    could_be = any(character.isnumeric() for character in words) or _MONTH.search(words)
    return bool(claimed and could_be and not _VAGUE.search(words))
