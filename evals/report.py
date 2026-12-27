"""Turn a saved run of evals/run.py into one page. Run: python evals/report.py [results.json]

It asks OpenAI nothing, so it is free. The page is docs/test-report.md.
"""

import json
import math
import statistics
import sys
from datetime import datetime
from pathlib import Path

from nora.config import ROOT
from run import accepted

HERE = Path(__file__).parent
PAGE = ROOT / "docs" / "test-report.md"

# What each suite is, in the order of the page.
SUITES = {
    "held_out": "Questions never used for tuning",
    "questions": "Questions also used for tuning",
    "unknown": "Questions the handbook can't answer, never used for tuning",
    "hard_uploads": "Questions about hard PDFs and scans of them, never used for tuning",
    "uploads": "Questions about simpler PDFs, also used for tuning",
    "proactive_held_out": "Heads-ups and jobs never used for tuning",
    "proactive": "Heads-ups and jobs also used for tuning",
    "web": "Questions for official websites",
    "letters": "Photos of made-up letters",
    "letter_pdfs": "Made-up letters as PDFs",
    "support": "Right sentences and their wrong twins, for the sentence check",
    "judge": "Failures with a known ruling, for the AI judge",
    "quote_judge": "Right sentences and their wrong twins, for the AI judge of quotes",
}
ANSWERS = ("held_out", "questions", "unknown", "hard_uploads", "uploads")  # what is asked in words
JUDGED = ("held_out", "questions", "unknown", "web")  # where a failure goes to the judge
TIMED = ("held_out", "questions")  # one question, one answer, as a member would ask


def at_most(values: list[float], share: float) -> float:
    """The value that this share of the cases doesn't go over, such as 0.95."""
    return sorted(values)[math.ceil(share * len(values)) - 1]


def cell(text: str) -> str:
    """Text that can't break out of its place in a table."""
    return " ".join(text.split()).replace("|", "\\|")


def scores(report: dict) -> list[str]:
    """How many cases of each suite passed, by code alone and with the judge."""
    lines = ["| What was tested | Cases | Passed code's checks | With the AI judge |"]
    lines.append("| --- | --- | --- | --- |")
    for name, about in SUITES.items():
        if rows := report.get(name):
            good = sum(not row["wrong"] for row in rows)
            judged = good + sum(accepted(row) for row in rows)
            # Only answers to questions go to the judge.
            with_judge = judged if name in JUDGED else "Not used"
            lines.append(f"| {about} (`{name}`) | {len(rows)} | {good} | {with_judge} |")
    return lines


def share(values: list[bool]) -> str:
    """How many are true, with the size of the sample. Never a bare percentage."""
    return f"{sum(values)} of {len(values)}" if values else "None asked"


def _measured(rows: list[dict], name: str) -> list[bool]:
    """One measure, from the cases it applies to."""
    found = [row.get("measures", {}).get(name) for row in rows]
    return [value for value in found if value is not None]


def by_skill(report: dict) -> list[str]:
    """Scores of their own for citations, for saying "I don't know" and for tables."""
    lines = [
        "| Suite | Cited an expected page | Said so when there was no answer "
        "| Said there was no answer when there was | Got the table questions right |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name in ANSWERS:
        if rows := report.get(name):
            tables = [not row["wrong"] for row in rows if row.get("measures", {}).get("table")]
            shown = [
                share(_measured(rows, "right_page")),
                share(_measured(rows, "said_unknown")),
                share(_measured(rows, "wrongly_unknown")),
                share(tables),
            ]
            lines.append(f"| `{name}` | {' | '.join(shown)} |")
    return lines


def scans_apart(rows: list[dict]) -> list[str]:
    """The hard questions, for each PDF as it is and as a scan."""
    found: dict[str, dict[bool, list[bool]]] = {}
    for row in rows:
        name = row["case"].split(":")[0]
        kinds = found.setdefault(name.removesuffix("_scan"), {False: [], True: []})
        kinds[name.endswith("_scan")].append(not row["wrong"])
    lines = [
        "| Hard PDF | Right answers | Right answers from a rough scan |",
        "| --- | --- | --- |",
    ]
    lines += [f"| {n} | {share(k[False])} | {share(k[True])} |" for n, k in found.items()]
    return lines


def opinions(report: dict) -> list[str]:
    """What the AI judge thinks of the quotes. Kept apart, because no code can settle it."""
    lines = ["| Suite | The AI judge says the cited pages back the whole answer |", "| --- | --- |"]
    doubts = []
    for name in ANSWERS:
        given = [(row, row["quotes"]) for row in report.get(name, []) if row.get("quotes")]
        if not given:
            continue
        ruled = [verdict["supported"] for _, verdict in given if verdict["supported"] is not None]
        lost = len(given) - len(ruled)
        note = f" ({lost} could not be judged)" if lost else ""
        lines.append(f"| `{name}` | {share(ruled)}{note} |")
        for row, verdict in given:
            if verdict["supported"] is False:
                doubts.append(f"- `{name}`, {cell(row['case'])}: {cell(verdict['reason'])}")
    if doubts:
        lines += ["", "Where it disagreed:", "", *doubts]
    return lines


def speed_and_cost(rows: list[dict]) -> list[str]:
    """How long the answers took and what they cost, for a typical one and a bad one."""
    seconds, costs = [r["seconds"] for r in rows], [r["cost"] for r in rows if "cost" in r]
    lines = ["| | Half were within | 95% were within | Highest | Average |"]
    lines.append("| --- | --- | --- | --- | --- |")
    for name, values, style in (
        ("Seconds for an answer", seconds, "{:.1f}"),
        ("Cost of an answer, in US cents", [100 * c for c in costs], "{:.2f}"),
    ):
        if values:
            found = (at_most(values, 0.5), at_most(values, 0.95), max(values))
            shown = [style.format(v) for v in (*found, statistics.mean(values))]
            lines.append(f"| {name} | {' | '.join(shown)} |")
    return lines


def misses(report: dict) -> list[str]:
    """Every case that failed a check, with what the judge made of it."""
    lines = []
    for name in SUITES:
        for row in report.get(name, []):
            if row["wrong"]:
                ruling = row.get("verdict", {}).get("ruling", "not judged")
                case = row["case"] if isinstance(row["case"], str) else json.dumps(row["case"])
                lines.append(f"| `{name}` | {cell(case)} | {cell('; '.join(row['wrong']))} | ")
                lines[-1] += f"{ruling} |"
    if not lines:
        return ["Nothing failed in this run."]
    return [
        "| Suite | Case | What the code found | AI judge |",
        "| --- | --- | --- | --- |",
        *lines,
    ]


def page(report: dict, ran_at: datetime) -> str:
    """The whole page as Markdown."""
    about = report.get("_about", {})
    rows = [row for name in TIMED for row in report.get(name, [])]
    given = [row["answer"] for row in rows if row["answer"]]
    unchecked = sum(answer.get("support", "checked") != "checked" for answer in given)
    models = ", ".join(f"`{model}` {job}" for job, model in about.get("models", {}).items())
    return "\n".join(
        [
            "# Test report",
            "",
            f"One run on {ran_at:%B} {ran_at.day}, {ran_at.year}. `evals/report.py` made this page "
            "from the saved results, so don't edit it by hand.",
            "",
            f"Models: {models}." if models else "",
            "",
            "## Accuracy",
            "",
            *scores(report),
            "",
            "Code checks facts such as dates, amounts, pages and quotes. When a check fails, an AI "
            "judge says if the answer is a real mistake or only worded differently. It can't "
            "overrule code on a fact. These are small samples, and answers vary from run to run.",
            "",
            '## Citations, "I don\'t know" and tables',
            "",
            "Code settles everything in this table.",
            "",
            *by_skill(report),
            "",
            "Code also compares every quote with its page, word for word, before an answer is "
            "shown, so a made-up quote never counts as a citation.",
            "",
            *scans_apart(report.get("hard_uploads", [])),
            "",
            "**An AI's opinion, kept apart.** A real quote can still fall short of its answer. "
            "A model reads each answer beside its quotes and the pages they are on, and says if "
            "they back it. It can be wrong itself: the `quote_judge` row above shows how it does "
            "when the right ruling is known.",
            "",
            *opinions(report),
            "",
            "## Speed and cost",
            "",
            *speed_and_cost(rows),
            "",
            f"From {len(rows)} typed questions, with {about.get('at_once', 'several')} asked at "
            "once, which can make each one slower than it is for a single member. Costs are "
            "worked out from the tokens used and the prices in `spending.py`. They include the "
            "check of each sentence, but not voice or the judge. An answer costs more when it "
            "needs a second try, or when OpenAI has no saved copy of the handbook.",
            "",
            f"Answers whose sentences could not be compared with their quotes: {unchecked} of "
            f"{len(given)}.",
            "",
            "## What failed",
            "",
            *misses(report),
            "",
            "## Make it again",
            "",
            "```bash",
            ".venv/bin/python evals/run.py && .venv/bin/python evals/report.py",
            "```",
            "",
            "The first command calls OpenAI. The second only reads the saved results.",
            "",
        ]
    )


def main() -> int:
    """Write the page from the newest results, or from the file that was named."""
    named = sys.argv[1:]
    path = Path(named[0]) if named else max((HERE / "results").glob("2*.json"), default=None)
    if path is None:
        print("No results yet. Run evals/run.py first.")
        return 1
    report = json.loads(path.read_text(encoding="utf-8"))
    if missing := SUITES.keys() - report.keys():
        # A page from part of a run would look like the whole one.
        print(f"{path.name} has no results for {', '.join(sorted(missing))}. Run every suite.")
        return 1
    PAGE.write_text(page(report, datetime.strptime(path.stem, "%Y%m%d-%H%M%S")), encoding="utf-8")
    print(f"Wrote {PAGE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
