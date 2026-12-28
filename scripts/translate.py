"""Translate Nora's fixed sentences with OpenAI (a few cents). Run after changing phrases.json:

    .venv/bin/python scripts/translate.py

They are translated once and saved, so they work even when OpenAI can't be reached. Sentences that
already have a translation are kept. A machine wrote these: have a speaker check them before real
use.
"""

import asyncio
import json
import re

from nora.answers.schemas import Language
from nora.config import ROOT, get_settings
from nora.openai_client import make_client
from pydantic import BaseModel, ConfigDict

FOLDER = ROOT / "frontend" / "src" / "lib"
PHRASES = FOLDER / "phrases.json"
OUTPUT = FOLDER / "translations.ts"

PROMPT = """\
Translate every sentence from an app that helps members of an Illinois Medicaid health plan.
- Use plain, warm, everyday {language} at a sixth-grade level, and the polite form of "you".
- Give exactly one translation for each sentence, in the same order.
- Keep {{names in braces}}, [square brackets], phone numbers, and the names Nora, OpenAI, Talk,
  PDF, JPEG, PNG and WebP exactly as they are.
- After the first use in {language}, keep these terms in English in parentheses, because they are
  printed on the letters: State Fair Hearing, External Independent Review, Dismissal Notice.
- Write every number as digits, even where {language} would rather use a word or a special ending:
  "2 days" keeps its 2, and "1 quote" keeps its 1.
- "Denied" means the plan refused to cover a service. "Appeal" is a formal request to change that.
- "Passed" means the date is over.
"""


class Translations(BaseModel):
    """The sentences in the same order as they were given."""

    model_config = ConfigDict(extra="forbid")
    translations: list[str]


def kept_parts(text: str) -> set[str]:
    """What a translation must not lose: placeholders, brackets and digits."""
    return set(re.findall(r"\{\w+\}|[\[\]]|\d+", text))


def saved() -> dict[str, dict[str, str]]:
    """The translations made so far."""
    found = re.search(r"= (\{.*\});", OUTPUT.read_text(), re.S) if OUTPUT.exists() else None
    return json.loads(found[1]) if found else {}


async def translate(client, model: str, language: Language, phrases: list[str]) -> dict[str, str]:
    """Translate the sentences, trying again for any that lost a part they must keep."""
    done: dict[str, str] = {}
    # Two tries together. Then one by one, because long phrases can come back split in two.
    turns = [phrases, phrases, *([p] for p in phrases for _ in range(2))]
    for turn in turns:
        left = [p for p in turn if p not in done]
        if not left:
            continue
        response = await client.responses.parse(
            model=model,
            input=[
                {"role": "developer", "content": PROMPT.format(language=language.value)},
                {"role": "user", "content": json.dumps(left, ensure_ascii=False)},
            ],
            text_format=Translations,
            reasoning={"effort": "low"},
            store=False,
        )
        given = response.output_parsed.translations
        if len(left) == 1:
            given = [" ".join(given)]  # a phrase with two sentences can come back in two pieces
        if len(given) == len(left):
            pairs = zip(left, given, strict=True)
            done |= {a: b for a, b in pairs if kept_parts(a) <= kept_parts(b)}
    for phrase in set(phrases) - done.keys():
        print(f"{language.value}: not translated, stays in English: {phrase}")
    return done


async def main() -> None:
    """Translate what is new, drop what is gone, and write the file the page uses."""
    settings = get_settings()
    client = make_client(settings).with_options(timeout=180)
    page = (FOLDER / "languages.ts").read_text()
    codes = dict(re.findall(r'name: "(\w+)".*?code: "(\w+)"', page))
    phrases, before = json.loads(PHRASES.read_text()), saved()

    async def one(language: Language) -> tuple[str, dict[str, str]]:
        """Bring one language up to date."""
        code = codes[language.value]
        have = {p: t for p, t in before.get(code, {}).items() if p in phrases}
        new = [p for p in phrases if p not in have]
        return code, have | await translate(client, settings.answer_model, language, new)

    results = dict(await asyncio.gather(*(one(la) for la in Language if la != Language.ENGLISH)))
    ordered = {c: {p: t[p] for p in phrases if p in t} for c, t in results.items()}
    text = json.dumps(ordered, indent=1, ensure_ascii=False)
    OUTPUT.write_text(
        "/** Nora's fixed sentences in other languages. Made by scripts/translate.py, so edit\n"
        " * phrases.json and run that instead. Corrections made here by hand are kept. */\n\n"
        f"export const TRANSLATIONS: Record<string, Record<string, string>> = {text};\n"
    )
    print({code: len(found) for code, found in ordered.items()}, "of", len(phrases))


if __name__ == "__main__":
    asyncio.run(main())
