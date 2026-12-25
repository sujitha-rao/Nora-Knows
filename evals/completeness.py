"""Count what Nora's answers leave out. Run: python evals/completeness.py [tuning|held_out] [runs]

The other suites check that what Nora says is right. This one checks that nothing a member must act
on is missing: a deadline, a cost, a condition or an exception. Each question in completeness.yaml
lists those facts. A strong model that never sees which version it grades says which of them the
answer states. Code then works out where a missing one was: in a quote the answer cites, beside it,
or on a page that was not cited.
"""

import asyncio
import json
import logging
import os
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

import yaml
from nora.answers.engine import AnswerEngine
from nora.answers.schemas import Answer
from nora.answers.verify import without_markers
from nora.config import get_settings
from nora.handbook.models import Handbook, normalize
from nora.main import load_handbook
from nora.openai_client import ask_model, make_client
from nora.spending import Budget
from pydantic import BaseModel, ConfigDict

HERE = Path(__file__).parent
AT_ONCE = 6  # requests in flight, to stay under the rate limit

GRADER = """\
You grade answers about a health plan handbook. You get a member's question, the answer they were
shown, a numbered list of facts, and a numbered list of details nobody asked for.
- stated: the numbers of the facts that a reader of the answer, or of the heads-up under it, would
  know. Judge the meaning, in any language, any order and any words, across several sentences. What
  matters is what the member would do. "Only with another adult aged 18 or older" gives "a child
  under 12 must ride with an adult", because the question gave the age. If a number, a time limit or
  a condition that changes what they would do is missing, the fact is not stated. A vague hint, such
  as "explain why" for "only for a good reason", is not enough.
- clutter: the numbers of the unneeded details that the answer itself brings up.
- needless: sentences of the answer itself that don't help with this question, copied. Usually
  empty. A phone number, a next step, or a limit that applies to this member is never needless.
"""


class Grade(BaseModel):
    """What the grader found."""

    model_config = ConfigDict(extra="forbid")
    stated: list[int]
    clutter: list[int]
    needless: list[str]


async def grade(client, settings, case: dict, answer: str, heads_up: str = "") -> Grade:
    """Have the judge's model compare one answer with the facts."""
    material = {
        "question": case["q"],
        "answer": without_markers(answer),
        "heads-up": heads_up,
        "facts": {n: f["means"] for n, f in enumerate(case["facts"], 1)},
        "details nobody asked for": dict(enumerate(case["clutter"], 1)),
    }
    response = await ask_model(
        client,
        settings,
        None,
        "grade an answer",
        model=settings.judge_model,
        input=[
            {"role": "developer", "content": GRADER},
            {"role": "user", "content": json.dumps(material, ensure_ascii=False)},
        ],
        text_format=Grade,
        reasoning={"effort": "medium"},
        max_output_tokens=3000,
        store=False,
    )
    return response.output_parsed


def where(fact: dict, answer: Answer, handbook: Handbook) -> str:
    """Where a missing fact was, seen from what the answer cites."""
    words = normalize(fact["words"])
    if any(words in normalize(c.quote) for c in answer.citations):
        return "in a cited quote"
    cited = {c.page for c in answer.citations}
    if fact["page"] in cited:
        return "same page"
    sections = {handbook.by_printed_page[n].section for n in cited if n}
    if handbook.by_printed_page[fact["page"]].section in sections:
        return "same section"
    return "another page" if cited else "nothing cited"


async def one_run(client, settings, handbook, cases: list[dict]) -> list[dict]:
    """Ask every question once and grade the answers."""
    budget = Budget(settings)
    engine = AnswerEngine(client, handbook, settings, budget)
    gate = asyncio.Semaphore(AT_ONCE)

    async def one(case: dict) -> dict:
        """One question, its time and its grade."""
        async with gate:
            started = time.perf_counter()
            answer = await engine.ask(case["q"], [])
            seconds = time.perf_counter() - started
        if answer.job:
            # Handed to the agent, which asks and answers in steps. There is no answer to grade.
            empty = {"answer": "", "heads_up": "", "language": answer.language, "quotes": []}
            nothing = {"words": 0, "facts": 0, "missed": [], "clutter": [], "needless": []}
            return {"q": case["q"], **empty, "seconds": seconds, **nothing, "job": answer.job}
        heads_up = answer.heads_up.text if answer.heads_up else ""
        found = await grade(client, settings, case, answer.answer, heads_up)
        missed = [f for n, f in enumerate(case["facts"], 1) if n not in found.stated]
        return {
            "q": case["q"],
            "answer": answer.answer,
            "heads_up": heads_up,
            "language": answer.language,
            "status": answer.status.value,
            "quotes": [f"p{c.page}: {c.quote}" for c in answer.citations],
            "seconds": seconds,
            "words": len(without_markers(answer.answer).split()),
            "facts": len(case["facts"]),
            "missed": [{**f, "where": where(f, answer, handbook)} for f in missed],
            "clutter": [case["clutter"][n - 1] for n in found.clutter if n <= len(case["clutter"])],
            "needless": found.needless,
            "withheld": not answer.verified,
        }

    first = await one(cases[0])  # fills the prompt cache
    rows = [first, *await asyncio.gather(*(one(case) for case in cases[1:]))]
    rows[0]["cost"] = budget.spent / len(cases)
    return rows


def summary(runs: list[list[dict]]) -> str:
    """The numbers of several runs, together and one by one."""
    rows = [row for run in runs for row in run]
    missed = [f for row in rows for f in row["missed"]]
    total = sum(row["facts"] for row in rows)
    each = ", ".join(str(sum(len(r["missed"]) for r in run)) for run in runs)
    seconds = [row["seconds"] for row in rows]
    return (
        f"missed {len(missed)}/{total} ({len(missed) / total:.0%}; by run {each}); "
        f"clutter {sum(len(r['clutter']) for r in rows)}; "
        f"needless {sum(len(r['needless']) for r in rows)}; "
        f"withheld {sum(r.get('withheld', False) for r in rows)}; "
        f"words {statistics.mean(r['words'] for r in rows if r['facts']):.0f}; "
        f"median {statistics.median(seconds):.1f}s, slowest {max(seconds):.1f}s; "
        f"cost {statistics.mean(run[0]['cost'] for run in runs):.4f}\n"
        f"  by type {dict(Counter(f['type'] for f in missed))}\n"
        f"  by place {dict(Counter(f['where'] for f in missed))}"
    )


async def main(half: str, times: int) -> list[list[dict]]:
    """Run one half several times, print the numbers, and return every answer."""
    logging.disable(logging.WARNING)
    settings = get_settings()
    handbook = load_handbook(settings)
    cases = yaml.safe_load((HERE / "completeness.yaml").read_text())[half]
    client = make_client(settings)
    runs = [await one_run(client, settings, handbook, cases) for _ in range(times)]
    print(f"{half}: {summary(runs)}")
    places = Counter(
        (r["q"], f["means"], f["where"]) for run in runs for r in run for f in r["missed"]
    )
    for (question, fact, place), count in places.most_common():
        print(f"  {count}x {question} | {fact} | {place}")
    return runs


if __name__ == "__main__":
    asked = sys.argv[1:]
    answers = asyncio.run(main(asked[0] if asked else "tuning", int(asked[1]) if asked[1:] else 3))
    if out := os.environ.get("OUT"):  # where to save every answer, for a closer look
        Path(out).write_text(json.dumps(answers, ensure_ascii=False, indent=1))
