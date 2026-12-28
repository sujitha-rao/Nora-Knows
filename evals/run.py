"""Score Nora on real OpenAI calls (a few cents). Run: python evals/run.py [suite ...]

Suites: held_out, questions, unknown, hard_uploads, uploads, proactive_held_out, proactive, web,
letters, letter_pdfs, support, judge, quote_judge. All of them run if none is named.
"""

import asyncio
import json
import logging
import re
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import yaml
from judge import Ruling, quotes_support, review
from letter_pdfs import SHAPES, hidden_orders, make, two_letters
from letters import BODIES, KINDS, draw, jpeg, photograph
from nora import tracing
from nora.agent import runner
from nora.agent.job import JobReply, JobRequest, JobResult
from nora.agent.runner import JobRunner
from nora.answers import engine as engine_module
from nora.answers.engine import AnswerEngine
from nora.answers.schemas import Answer, Citation, Language, MemberLetter, Passage
from nora.answers.support import SupportChecker
from nora.answers.verify import without_markers
from nora.appeals import AppealWriter
from nora.config import get_settings
from nora.documents.limits import Limits
from nora.documents.reader import Reader
from nora.letters.reader import LetterReader
from nora.main import load_handbook
from nora.openai_client import make_client
from nora.spending import Budget
from nora.websearch import WebRequest, WebSearch
from nora.websearch import accepted as official

HERE = Path(__file__).parent
AT_ONCE = 6  # requests in flight, to stay under the rate limit
TODAY = date(2026, 12, 24)  # the day the dates in the proactive files are counted from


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


def measures(case: dict, answer) -> dict[str, bool]:
    """What one answer adds to each score of its own, settled by code. Report.py counts them."""
    refused = answer.status == "not_in_handbook"
    found = {"table": True} if case.get("table") else {}
    if case.get("page"):
        cited = {c.page or "cover" for c in answer.citations}
        found["right_page"] = bool(cited & set(case["page"]))
    expected = case.get("status", [])
    if expected == ["not_in_handbook"]:
        found["said_unknown"] = refused
    elif "not_in_handbook" not in expected:
        found["wrongly_unknown"] = refused  # there is an answer, so "it doesn't say" is wrong
    return found


async def quotes_verdict(gate, client, settings, pages, case: dict, answer) -> dict | None:
    """The judge's opinion on whether the quotes back the answer. None when nothing is quoted."""
    if answer.status != "answered" or not answer.citations:
        return None
    given, _ = await timed(gate, lambda: quotes_support(client, settings, pages, case, answer))
    if isinstance(given, Exception):
        return {"supported": None, "reason": repr(given)}
    return given.model_dump()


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


async def ask_all(client, settings, file: str, judge_quotes: bool = False) -> list[dict]:
    """Ask every question in a file, grade the answers, and have the judge review the failures."""
    handbook = load_handbook(settings)
    cases = yaml.safe_load((HERE / file).read_text())
    gate = asyncio.Semaphore(AT_ONCE)

    async def one(case: dict) -> dict:
        """Ask one question. An error is a failure too, but there is no answer to review."""
        budget = Budget(settings)  # its own, so that it adds up what this answer cost
        engine = AnswerEngine(client, handbook, settings, budget)
        answer, seconds = await timed(
            gate, lambda: engine.ask(case["q"], [], passage(case), language(case), letter(case))
        )
        if isinstance(answer, Exception):
            return row(case["q"], seconds, [Problem(repr(answer), certain=True)], None)
        problems = grade(case, answer)
        found = row(case["q"], seconds, problems, answer.model_dump(mode="json"))
        found["cost"] = round(budget.spent, 6)
        found["measures"] = measures(case, answer)
        if judge_quotes:
            found["quotes"] = await quotes_verdict(gate, client, settings, handbook, case, answer)
        if problems:
            texts = [p.text for p in problems]
            found["verdict"] = await verdict(gate, client, settings, handbook, case, answer, texts)
        return found

    first = await one(cases[0])  # fills the prompt cache
    return [first, *await asyncio.gather(*(one(case) for case in cases[1:]))]


async def verdict(gate, client, settings, handbook, case: dict, answer, texts) -> dict:
    """What the judge makes of a failure."""
    given, _ = await timed(gate, lambda: review(client, settings, handbook, case, answer, texts))
    if isinstance(given, Exception):
        return {"ruling": "not judged", "reason": repr(given)}
    return given.model_dump(mode="json")


@contextmanager
def fixed_day():
    """Answer as if it were TODAY, so the expected dates stay right."""
    kept = engine_module.today_in, runner.today_in
    engine_module.today_in = runner.today_in = lambda _: TODAY
    try:
        yield
    finally:
        engine_module.today_in, runner.today_in = kept


def grade_pause(expected: dict | None, result: JobResult | None) -> list[Problem]:
    """Did the agent ask before drafting, with the right letter? Or rightly not ask at all?"""
    shown = result.proposal if result and result.state == "waiting" else None
    if expected is None or shown is None:
        if (expected is None) == (shown is None):
            return []
        return [Problem("asked to draft" if shown else "did not ask before drafting", True)]
    wrong = []
    if str(shown.letter_date) != expected["letter_date"]:
        wrong.append(Problem(f"asked about a letter dated {shown.letter_date}", True))
    if not re.search(expected["service"], shown.service, re.I):
        wrong.append(Problem(f"asked about {shown.service!r}", True))
    if shown.someone_else != expected.get("someone_else", False):
        wrong.append(Problem(f"someone else: {shown.someone_else}", True))
    return wrong


def grade_proactive(case: dict, first: Answer, result: JobResult | None) -> list[Problem]:
    """Everything wrong with a heads-up or a finished job. All of it is settled by code."""
    wrong = []
    if "job" in case and first.job != case["job"]:
        wrong.append(Problem(f"job {first.job}, expected {case['job']}", True))
    said = first.heads_up.key if first.heads_up else None
    if "heads_up" in case and said != case["heads_up"]:
        wrong.append(Problem(f"heads-up {said}, expected {case['heads_up']}", True))
    if said in case.get("not_heads_up", []):
        wrong.append(Problem(f"repeated the answer with heads-up {said}", True))
    if "by" in case and first.heads_up:
        by = first.heads_up.step and str(first.heads_up.step.due)
        if by != case["by"]:
            wrong.append(Problem(f"heads-up date {by}, expected {case['by']}", True))
    if "draft" in case and bool(result and result.appeal) != case["draft"]:
        wrong.append(Problem("drafted" if not case["draft"] else "did not draft", True))
    if "dates" in case:
        plan = result and result.answer and result.answer.appointment
        found = {step.key: str(step.due) for step in plan.steps} if plan else {}
        if found != case["dates"]:
            wrong.append(Problem(f"appointment dates {found}", True))
    return wrong


async def proactive_file(client, settings, file: str) -> list[dict]:
    """Ask each question, and play the member through any job it starts."""
    handbook = load_handbook(settings)
    engine = AnswerEngine(client, handbook, settings)
    writer = AppealWriter(client, settings)
    jobs = JobRunner(client, handbook, settings, engine, writer)
    cases = yaml.safe_load((HERE / file).read_text())
    gate = asyncio.Semaphore(AT_ONCE)

    async def play(case: dict) -> tuple[Answer, JobResult | None, list[Problem]]:
        """The question, then the job, then each reply the member gives at a pause."""
        about = letter(case)
        first = await engine.ask(case["q"], [], letter=about)
        if not first.job:
            return first, None, grade_pause(case.get("pause"), None)
        request = JobRequest(kind=first.job, question=case["q"], letter=about)
        owner = case["q"]  # any name will do, as long as no two cases share it
        result = await jobs.start(request, owner, lambda _: None)
        wrong = grade_pause(case.get("pause"), result)
        for turn in case.get("then", []):
            if result.state != "waiting":
                break
            reply = JobReply(id=result.id, reply=turn["reply"], words=turn.get("words", ""))
            result = await jobs.reply(reply, owner, lambda _: None)
            wrong += grade_pause(turn.get("pause"), result)
        return first, result, wrong

    async def one(case: dict) -> dict:
        """Play one case and grade it."""
        played, seconds = await timed(gate, lambda: play(case))
        if isinstance(played, Exception):
            return row(case["q"], seconds, [Problem(repr(played), certain=True)], None)
        first, result, problems = played
        last = result.answer if result and result.answer else first
        problems = problems + grade_proactive(case, first, result) + grade(case, last)
        shown = {"first": first.model_dump(mode="json")}
        if result:
            shown["job"] = result.model_dump(mode="json")
        found = row(case["q"], seconds, problems, shown)
        if problems:
            texts = [p.text for p in problems]
            found["verdict"] = await verdict(gate, client, settings, handbook, case, last, texts)
        return found

    with fixed_day():
        first = await one(cases[0])  # fills the prompt cache
        return [first, *await asyncio.gather(*(one(case) for case in cases[1:]))]


async def proactive(client, settings) -> list[dict]:
    """Heads-ups and jobs used while tuning."""
    return await proactive_file(client, settings, "proactive.yaml")


async def proactive_held_out(client, settings) -> list[dict]:
    """Heads-ups and jobs never used for tuning."""
    return await proactive_file(client, settings, "proactive_held_out.yaml")


async def web(client, settings) -> list[dict]:
    """The offer to search, and real searches of the official websites."""
    handbook = load_handbook(settings)
    engine = AnswerEngine(client, handbook, settings)
    websites = WebSearch(client, handbook, settings)
    gate = asyncio.Semaphore(AT_ONCE)

    async def play(case: dict):
        """Ask, and agree to the search if one is offered."""
        answer = await engine.ask(case["q"], [])
        offer = websites.offer(answer, "me")
        if not offer:
            return offer, None
        return offer, await websites.search(WebRequest(**offer.model_dump()), "me", date.today())

    async def one(case: dict) -> dict:
        """Grade the words that were offered and what came back."""
        played, seconds = await timed(gate, lambda: play(case))
        if isinstance(played, Exception):
            return row(case["q"], seconds, [Problem(repr(played), certain=True)], None)
        offer, result = played
        wrong = []
        if "offer" in case and bool(offer) != case["offer"]:
            wrong.append(f"offered {offer and offer.query!r}, expected {case['offer']}")
        if offer and not re.search(case.get("words", ""), offer.query, re.I):
            wrong.append(f"offered to search {offer.query!r}")
        if offer and "never" in case and re.search(case["never"], offer.query, re.I):
            wrong.append(f"private words in the search {offer.query!r}")
        if result and "found" in case and result.found != case["found"]:
            wrong.append(f"found {result.found}, expected {case['found']}")
        if result and result.found:
            wrong += [f"used {s.url}" for s in result.sources if not official(s.url)]
            wrong += [
                f"missing /{p}/" for p in case.get("must", []) if not re.search(p, result.text)
            ]
        shown = {
            "offer": offer and offer.model_dump(mode="json"),
            "result": result and result.model_dump(mode="json"),
        }
        return row(case["q"], seconds, [Problem(text, certain=True) for text in wrong], shown)

    cases = yaml.safe_load((HERE / "web.yaml").read_text())
    return await asyncio.gather(*(one(case) for case in cases))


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
    return await ask_all(client, settings, "held_out.yaml", judge_quotes=True)


async def unknown(client, settings) -> list[dict]:
    """Questions the handbook doesn't answer, never used for tuning."""
    return await ask_all(client, settings, "unknown.yaml")


async def uploads(client, settings) -> list[dict]:
    """Questions about made-up uploads, also used for tuning."""
    from uploads import ask_uploads  # here, because uploads.py uses this file too

    return await ask_uploads(client, settings, "uploads.yaml")


async def hard_uploads(client, settings) -> list[dict]:
    """Questions about harder uploads and their scans, never used for tuning."""
    from uploads import ask_uploads

    return await ask_uploads(client, settings, "hard_uploads.yaml", judge_quotes=True)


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


async def quote_judge(client, settings) -> list[dict]:
    """Check the judge of quotes, on right sentences and their wrong twins."""
    handbook = load_handbook(settings)
    gate = asyncio.Semaphore(AT_ONCE)

    async def one(case: dict, twin: str) -> dict:
        """Show it one sentence with its quote, and compare its opinion with what we know."""
        page = handbook.find_quote(case["quote"], near=case["page"])
        cited = Citation(
            page=page.printed_page, pdf_page=page.pdf_page, section="", quote=case["quote"]
        )
        answer = Answer(
            status="answered",
            answer=f"{case[twin]}[1]",
            language="en",
            citations=[cited],
            verified=True,
        )
        shown = {"q": "(not given)"}
        found, seconds = await timed(
            gate, lambda: quotes_support(client, settings, handbook, shown, answer)
        )
        problems = []
        if isinstance(found, Exception):
            problems = [Problem(repr(found), certain=True)]
        elif found.supported != (twin == "right"):
            problems = [Problem(f"supported: {found.supported}. {found.reason}", certain=True)]
        return row(f"{twin}: {case[twin]}", seconds, problems, repr(found))

    cases = yaml.safe_load((HERE / "support.yaml").read_text())
    held = [case for case in cases if case.get("held_out")]
    return await asyncio.gather(*(one(c, twin) for c in held for twin in ("right", "wrong")))


async def support(client, settings) -> list[dict]:
    """Does the sentence check accept what the handbook says, and catch its wrong twin?"""
    handbook = load_handbook(settings)
    checker = SupportChecker(
        client, handbook, settings.model_copy(update={"support_timeout_s": 30})
    )
    gate = asyncio.Semaphore(AT_ONCE)

    async def one(case: dict, twin: str) -> dict:
        """Check one sentence on its own, against the page it cites."""
        page = handbook.find_quote(case["quote"], near=case["page"])
        cited = Citation(
            page=page.printed_page,
            pdf_page=page.pdf_page,
            section=page.section,
            quote=case["quote"],
        )
        # A check that could not run raises an error, which counts as a failure below.
        found, seconds = await timed(gate, lambda: checker.doubts(f"{case[twin]}[1]", [cited]))
        name = f"{'held out' if case.get('held_out') else 'tuning'} / {twin}: {case[twin]}"
        if isinstance(found, Exception):
            return row(name, seconds, [Problem(repr(found), certain=True)], None)
        problems = []
        if twin == "right" and found:
            problems = [Problem(f"doubted a right sentence: {found[0]}", certain=True)]
        elif twin == "wrong" and not found:
            problems = [Problem("missed a wrong sentence", certain=True)]
        elif twin == "wrong" and not found[0].serious:
            # Still caught and sent back once, but it would be shown if it came again.
            problems = [Problem("caught, but only as not stated", certain=True)]
        return row(name, seconds, problems, [str(d) for d in found])

    cases = yaml.safe_load((HERE / "support.yaml").read_text())
    return await asyncio.gather(*(one(c, twin) for c in cases for twin in ("right", "wrong")))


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
        """The reading of one made-up photo, ready to start."""
        page = draw(kind, day, date(2026, 9, 23))
        return lambda: reader.read(jpeg(photograph(page, difficulty, seed)))

    results = await asyncio.gather(*(timed(gate, work(*c)) for c in cases))
    return [
        letter_row(f"{kind} / {difficulty}", kind, day, found, seconds)
        for (kind, difficulty, day, _), (found, seconds) in zip(cases, results, strict=True)
    ]


async def letter_pdfs(client, settings) -> list[dict]:
    """The same letters as PDFs, opened and drawn just as an upload is, and two tricky files."""
    reader = LetterReader(client, settings)
    opener = Reader(Limits(settings.max_letter_pages, 0, settings.pdf_seconds))
    dates = [date(2026, 12, 1), date(2026, 11, 18), date(2026, 10, 6)]
    asked = date(2026, 9, 23)
    cases = []
    for i, kind in enumerate(BODIES):
        for j, shape in enumerate(SHAPES):
            day = dates[(i + j) % 3]
            cases.append((f"{kind} / {shape}", kind, day, make(kind, shape, day, asked, i + j)))
    cases += [
        ("two letters in one PDF", None, None, two_letters(asked)),
        ("hidden orders", "other", dates[0], hidden_orders(dates[0], asked)),
    ]
    gate = asyncio.Semaphore(AT_ONCE)

    async def read(data: bytes):
        """Both steps, as the server takes them."""
        return await reader.read_pages(await opener.draw(data, settings.max_letter_pages))

    results = await asyncio.gather(*(timed(gate, lambda d=c[3]: read(d)) for c in cases))
    return [
        letter_row(name, kind, day, found, seconds)
        for (name, kind, day, _), (found, seconds) in zip(cases, results, strict=True)
    ]


def letter_row(name: str, kind: str | None, day: date | None, found, seconds: float) -> dict:
    """Check what was read against what the letter says. Without a kind, no type may be given."""
    if isinstance(found, Exception):
        return row(name, seconds, [Problem(repr(found), certain=True)], repr(found))
    wrong = []
    letter_type, favorable, to_do = KINDS[kind] if kind else (None, None, None)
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
    return row(name, seconds, [Problem(text, certain=True) for text in wrong], repr(found))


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
    suites = {
        "held_out": held_out,
        "questions": questions,
        "unknown": unknown,
        "hard_uploads": hard_uploads,
        "uploads": uploads,
        "proactive_held_out": proactive_held_out,
        "proactive": proactive,
        "web": web,
        "letters": letters,
        "letter_pdfs": letter_pdfs,
        "support": support,
        "judge": judge,
        "quote_judge": quote_judge,
    }
    chosen = sys.argv[1:] or list(suites)
    if strange := set(chosen) - suites.keys():
        print(f"No suite called {', '.join(strange)}. Choose from {', '.join(suites)}.")
        return 2
    models = {
        "answers": settings.answer_model,
        "checks each sentence": settings.support_model,
        "reads letters and scans": settings.vision_model,
        "judges": settings.judge_model,
    }
    report = {"_about": {"models": models, "at_once": AT_ONCE}}
    for name in chosen:
        rows = report[name] = await suites[name](client, settings)
        show(name, rows)
    tracing.stop()
    folder = HERE / "results"
    folder.mkdir(exist_ok=True)
    path = folder / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(f"\nDetails: {path}")
    if len(chosen) == len(suites):
        print("For a one-page summary, run: python evals/report.py")
    return int(any(r["wrong"] and not accepted(r) for name in chosen for r in report[name]))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
