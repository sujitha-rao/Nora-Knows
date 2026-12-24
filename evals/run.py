"""Score Nora on real OpenAI calls (a few cents). Run: python evals/run.py [suite ...]

Suites: questions, held_out, letters, judge. All of them run if none is named.
"""

import asyncio
import json
import logging
import re
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import yaml
from judge import Ruling, review
from letters import BODIES, KINDS, draw, jpeg, photograph
from nora import tracing
from nora.answers.engine import AnswerEngine
from nora.answers.schemas import Answer, Language, MemberLetter, Passage
from nora.answers.verify import without_markers
from nora.config import get_settings
from nora.letters.reader import LetterReader
from nora.main import load_handbook
from nora.openai_client import make_client

HERE = Path(__file__).parent
AT_ONCE = 6  # requests in flight, to stay under the rate limit


@dataclass
class Problem:
    """One failed check. `certain` means a fact code can settle, which the judge can't overrule."""

    text: str
    certain: bool = False


def grade(case: dict, answer) -> list[Problem]:
    """List everything wrong with an answer. An empty list is a pass."""
    text = without_markers(answer.answer)
    pages = {c.page or "cover" for c in answer.citations}
    ages = {row.age for c in answer.citations for row in c.rows}
    # A pattern with a digit in it is looking for a date, an amount or a phone number.
    wrong = [
        Problem(f"missing /{p}/", certain=bool(re.search(r"\d", p)))
        for p in case.get("must", [])
        if not re.search(p, text, re.I | re.M)
    ]
    wrong += [
        Problem(f"should not say /{p}/", certain=True)
        for p in case.get("not", [])
        if re.search(p, text, re.I)
    ]
    if case.get("page") and not pages & set(case["page"]):
        wrong.append(Problem(f"cited {sorted(pages, key=str)}, expected one of {case['page']}"))
    expected = case.get("status") or (["answered"] if case.get("page") else None)
    if expected and answer.status not in expected:
        missed_emergency = expected == ["emergency"]
        wrong.append(Problem(f"status {answer.status}, expected {expected}", missed_emergency))
    # A rule such as "once between 15 and 17" may mark one row besides the child's own.
    if "ages" in case and (not ages >= set(case["ages"]) or len(ages) > len(case["ages"]) + 1):
        wrong.append(Problem(f"marked chart rows {sorted(ages)}, expected {case['ages']}", True))
    if answer.citations and "[1]" not in answer.answer:
        wrong.append(Problem("no marker beside the claim", certain=True))
    if case.get("replies_in", answer.language) != answer.language:
        wrong.append(Problem(f"replied in {answer.language}, not {case['replies_in']}", True))
    if case.get("due"):
        found = {d.key: str(d.due) for d in answer.deadlines.deadlines} if answer.deadlines else {}
        if case.get("subset"):  # only these dates matter
            found = {key: day for key, day in found.items() if key in case["due"]}
        if found != case["due"]:
            wrong.append(Problem(f"due dates {found}", certain=True))
    if not answer.verified and answer.status != "emergency":
        wrong.append(Problem("failed the quote check", certain=True))
    return wrong


def passage(case: dict) -> Passage | None:
    """The highlighted words that go with a question, if any."""
    return Passage(**case["passage"]) if "passage" in case else None


def language(case: dict) -> Language | None:
    """The language picked for a question, if any."""
    return Language(case["language"]) if "language" in case else None


def letter(case: dict) -> MemberLetter | None:
    """The letter already read in the conversation, if any."""
    return MemberLetter(**case["letter"]) if "letter" in case else None


async def timed(gate, work):
    """Run one case when there is room, and keep a failure instead of stopping the rest."""
    async with gate:
        started = time.perf_counter()
        try:
            result = await work()
        except Exception as error:
            result = error
        return result, time.perf_counter() - started


async def ask_all(client, settings, file: str) -> list[dict]:
    """Ask every question in a file, grade the answers, and have the judge review the failures."""
    handbook = load_handbook(settings)
    engine = AnswerEngine(client, handbook, settings)
    cases = yaml.safe_load((HERE / file).read_text())
    gate = asyncio.Semaphore(AT_ONCE)

    async def one(case: dict) -> dict:
        """Ask one question. An error is a failure too, but there is no answer to review."""
        answer, seconds = await timed(
            gate, lambda: engine.ask(case["q"], [], passage(case), language(case), letter(case))
        )
        if isinstance(answer, Exception):
            return row(case["q"], seconds, [Problem(repr(answer), certain=True)], None)
        problems = grade(case, answer)
        found = row(case["q"], seconds, problems, answer.model_dump(mode="json"))
        if problems:
            texts = [p.text for p in problems]
            verdict, _ = await timed(
                gate, lambda: review(client, settings, handbook, case, answer, texts)
            )
            if isinstance(verdict, Exception):
                found["verdict"] = {"ruling": "not judged", "reason": repr(verdict)}
            else:
                found["verdict"] = verdict.model_dump(mode="json")
        return found

    first = await one(cases[0])  # fills the prompt cache
    return [first, *await asyncio.gather(*(one(case) for case in cases[1:]))]


def row(name: str, seconds: float, problems: list[Problem], answer) -> dict:
    """One line of the report."""
    return {
        "case": name,
        "seconds": round(seconds, 1),
        "wrong": [p.text for p in problems],
        "certain": any(p.certain for p in problems),
        "answer": answer,
    }


def accepted(row: dict) -> bool:
    """Did the judge accept a failure that is only about wording? Never for a certain one."""
    return not row["certain"] and row.get("verdict", {}).get("ruling") == Ruling.ACCEPTABLE


async def questions(client, settings) -> list[dict]:
    """The questions used while tuning. They catch things that used to work and stopped."""
    return await ask_all(client, settings, "questions.yaml")


async def held_out(client, settings) -> list[dict]:
    """Questions never used for tuning. They show how Nora does on something new."""
    return await ask_all(client, settings, "held_out.yaml")


async def judge(client, settings) -> list[dict]:
    """Check the judge itself, on failures whose right ruling is known."""
    handbook = load_handbook(settings)
    cases = yaml.safe_load((HERE / "judge_cases.yaml").read_text())
    gate = asyncio.Semaphore(AT_ONCE)

    async def one(case: dict) -> dict:
        """Give the judge a made-up answer and compare its ruling with ours."""
        answer = Answer(
            status="answered", answer=case["answer"], language="en", citations=[], verified=True
        )
        # The judge must not see the ruling we expect.
        shown = {key: value for key, value in case.items() if key != "ruling"}
        found, seconds = await timed(
            gate, lambda: review(client, settings, handbook, shown, answer, case["failed"])
        )
        ruling = repr(found) if isinstance(found, Exception) else found.ruling.value
        problems = []
        if ruling != case["ruling"]:
            problems = [Problem(f"ruled {ruling}, expected {case['ruling']}", certain=True)]
        return row(f"{case['q']} -> {case['ruling']}", seconds, problems, repr(found))

    first = await one(cases[0])  # fills the prompt cache
    return [first, *await asyncio.gather(*(one(case) for case in cases[1:]))]


async def letters(client, settings) -> list[dict]:
    """Read made-up letters of every kind, each clean, photographed and by webcam."""
    reader = LetterReader(client, settings)
    dates = [date(2026, 12, 1), date(2026, 11, 18), date(2026, 10, 6)]
    cases = [
        (kind, difficulty, dates[(i + j) % 3], i * 10 + j)
        for i, kind in enumerate(BODIES)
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
            letter_type, favorable, to_do = KINDS[kind]
            if found.letter_type != letter_type:
                wrong.append(f"type {found.letter_type}")
            if favorable is not None and bool(found.favorable) != favorable:
                wrong.append(f"favorable {found.favorable}, expected {favorable}")
            if found.asks_for_money != (kind == "scam"):
                wrong.append(f"asks for money: {found.asks_for_money}")
            if to_do and to_do not in (found.to_do or ""):
                wrong.append(f"to do {found.to_do!r}, expected {to_do}")
            if found.letter_date != day:
                wrong.append(f"date {found.letter_date}, expected {day}")
            if re.search(r"Jordan|0000|1980", found.decision or ""):
                wrong.append("personal details in the summary")
        # These are all facts, so there is nothing for the judge to weigh.
        problems = [Problem(text, certain=True) for text in wrong]
        rows.append(row(f"{kind} / {difficulty}", seconds, problems, repr(found)))
    return rows


def show(name: str, rows: list[dict]) -> None:
    """Print a suite's score, and each failure with the judge's verdict."""
    good, worded = sum(not r["wrong"] for r in rows), sum(accepted(r) for r in rows)
    times = sorted(r["seconds"] for r in rows)
    print(
        f"\n{name}: {good}/{len(rows)} passed the checks"
        + (f", {good + worded}/{len(rows)} counting wording the judge accepted" if worded else "")
        + f". Median {times[len(times) // 2]}s, max {times[-1]}s"
    )
    for r in rows:
        if r["wrong"]:
            label = "WORDING" if accepted(r) else "FAIL"
            print(f"  {label} {r['case']}\n       {'; '.join(r['wrong'])}")
            if verdict := r.get("verdict"):
                print(f"       Judge: {verdict['ruling']}. {verdict['reason']}")


async def main() -> int:
    """Run the chosen suites, print a summary and save the details."""
    logging.basicConfig(level=logging.WARNING)
    logging.disable(logging.WARNING)
    settings = get_settings()
    client = make_client(settings)
    if client is None:
        print("Add OPENAI_API_KEY to .env first.")
        return 2
    # With NORA_TRACING=true, each run can be explored in Phoenix under "nora-evals".
    tracing.start(settings, project="nora-evals")
    suites = {"questions": questions, "held_out": held_out, "letters": letters, "judge": judge}
    chosen = sys.argv[1:] or list(suites)
    if unknown := set(chosen) - suites.keys():
        print(f"No suite called {', '.join(unknown)}. Choose from {', '.join(suites)}.")
        return 2
    report = {}
    for name in chosen:
        rows = report[name] = await suites[name](client, settings)
        show(name, rows)
    tracing.stop()
    folder = HERE / "results"
    folder.mkdir(exist_ok=True)
    path = folder / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(f"\nDetails: {path}")
    return int(any(r["wrong"] and not accepted(r) for rows in report.values() for r in rows))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
