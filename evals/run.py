"""Score Nora on real OpenAI calls (a few cents). Run: python evals/run.py [questions|letters]"""

import asyncio
import json
import logging
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path

import yaml
from letters import draw, jpeg, photograph
from nora.answers.engine import AnswerEngine
from nora.answers.schemas import Language, Passage
from nora.config import get_settings
from nora.letters.reader import LetterReader
from nora.main import load_handbook
from nora.openai_client import make_client

HERE = Path(__file__).parent
AT_ONCE = 6  # requests in flight, to stay under the rate limit


def grade(case: dict, answer) -> list[str]:
    """List everything wrong with an answer. An empty list is a pass."""
    text = answer.answer
    pages = {c.page for c in answer.citations}
    wrong = [f"missing /{p}/" for p in case.get("must", []) if not re.search(p, text, re.I | re.M)]
    wrong += [f"should not say /{p}/" for p in case.get("not", []) if re.search(p, text, re.I)]
    if case.get("page") and not pages & set(case["page"]):
        wrong.append(f"cited {sorted(pages)}, expected one of {case['page']}")
    expected = case.get("status") or (["answered"] if case.get("page") else None)
    if expected and answer.status not in expected:
        wrong.append(f"status {answer.status}, expected {expected}")
    if case.get("replies_in", answer.language) != answer.language:
        wrong.append(f"replied in {answer.language}, expected {case['replies_in']}")
    if case.get("due"):
        found = {d.key: str(d.due) for d in answer.deadlines.deadlines} if answer.deadlines else {}
        if found != case["due"]:
            wrong.append(f"due dates {found}")
    if not answer.verified and answer.status != "emergency":
        wrong.append("failed the quote check")
    return wrong


def passage(case: dict) -> Passage | None:
    """The highlighted words that go with a question, if any."""
    return Passage(**case["passage"]) if "passage" in case else None


def language(case: dict) -> Language | None:
    """The language picked for a question, if any."""
    return Language(case["language"]) if "language" in case else None


async def timed(gate, work):
    """Run one case when there is room, and keep a failure instead of stopping the rest."""
    async with gate:
        started = time.perf_counter()
        try:
            result = await work()
        except Exception as error:
            result = error
        return result, time.perf_counter() - started


async def questions(client, settings) -> list[dict]:
    """Ask every question in questions.yaml and grade the answers."""
    engine = AnswerEngine(client, load_handbook(settings), settings)
    cases = yaml.safe_load((HERE / "questions.yaml").read_text())
    gate = asyncio.Semaphore(AT_ONCE)
    first = await timed(gate, lambda: engine.ask(cases[0]["q"], []))  # fills the prompt cache
    rest = await asyncio.gather(
        *(
            timed(gate, lambda c=c: engine.ask(c["q"], [], passage(c), language(c)))
            for c in cases[1:]
        )
    )
    rows = []
    for case, (answer, seconds) in zip(cases, [first, *rest], strict=True):
        failed = isinstance(answer, Exception)
        rows.append(
            {
                "case": case["q"],
                "seconds": round(seconds, 1),
                "wrong": [repr(answer)] if failed else grade(case, answer),
                "answer": None if failed else answer.model_dump(mode="json"),
            }
        )
    return rows


async def letters(client, settings) -> list[dict]:
    """Read nine made-up letters: three kinds, each clean, photographed and by webcam."""
    reader = LetterReader(client, settings)
    dates = [date(2026, 12, 1), date(2026, 11, 18), date(2026, 10, 6)]
    cases = [
        (kind, difficulty, dates[(i + j) % 3], i * 10 + j)
        for i, kind in enumerate(
            ("adverse_benefit_determination", "appeal_decision_notice", "other")
        )
        for j, difficulty in enumerate(("clean", "photo", "webcam"))
    ]
    gate = asyncio.Semaphore(AT_ONCE)

    def work(kind, difficulty, day, seed):
        page = draw(kind, day, date(2026, 9, 23))
        return lambda: reader.read(jpeg(photograph(page, difficulty, seed)))

    results = await asyncio.gather(*(timed(gate, work(*c)) for c in cases))
    rows = []
    for (kind, difficulty, day, _), (found, seconds) in zip(cases, results, strict=True):
        wrong = []
        if isinstance(found, Exception):
            wrong = [repr(found)]
        else:
            if found.letter_type != (None if kind == "other" else kind):
                wrong.append(f"type {found.letter_type}")
            if found.letter_date != day:
                wrong.append(f"date {found.letter_date}, expected {day}")
            if re.search(r"Jordan|0000|1980", found.decision or ""):
                wrong.append("personal details in the summary")
        rows.append(
            {
                "case": f"{kind} / {difficulty}",
                "seconds": round(seconds, 1),
                "wrong": wrong,
                "answer": repr(found),
            }
        )
    return rows


async def main() -> int:
    """Run the chosen suites, print a summary and save the details."""
    logging.basicConfig(level=logging.WARNING)
    logging.disable(logging.WARNING)
    settings = get_settings()
    client = make_client(settings)
    if client is None:
        print("Add OPENAI_API_KEY to .env first.")
        return 2
    suites = {"questions": questions, "letters": letters}
    chosen = sys.argv[1:] or list(suites)
    report = {}
    for name in chosen:
        rows = report[name] = await suites[name](client, settings)
        good = sum(not r["wrong"] for r in rows)
        times = sorted(r["seconds"] for r in rows)
        median = times[len(times) // 2]
        print(f"\n{name}: {good}/{len(rows)} passed, median {median}s, max {times[-1]}s")
        for row in rows:
            if row["wrong"]:
                print(f"  FAIL {row['case']}\n       {'; '.join(row['wrong'])}")
    folder = HERE / "results"
    folder.mkdir(exist_ok=True)
    path = folder / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(f"\nDetails: {path}")
    return int(any(r["wrong"] for rows in report.values() for r in rows))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
