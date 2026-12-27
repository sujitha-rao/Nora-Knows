"""The accuracy check's own rules. Nothing here calls OpenAI."""

import json
import sys
from datetime import datetime

import pytest
import yaml
from nora.answers.schemas import Answer, Citation
from nora.config import ROOT

sys.path.insert(0, str(ROOT / "evals"))
import report  # noqa: E402
import run  # noqa: E402 (it lives outside the package)
import to_phoenix  # noqa: E402


def answer(text: str) -> Answer:
    """A checked answer with nothing but words in it."""
    return Answer(status="answered", answer=text, citations=[], verified=True)


def judged(case: dict, text: str, ruling: str) -> dict:
    """A graded case with a verdict already given."""
    found = run.row("q", 1, run.grade(case, answer(text)), None)
    return found | {"verdict": {"ruling": ruling, "reason": ""}}


def test_the_judge_can_accept_wording():
    """A right answer in other words should not count against Nora."""
    assert run.accepted(judged({"must": ["any time"]}, "Whenever you like", "acceptable"))
    assert not run.accepted(judged({"must": ["any time"]}, "Only in May", "mistake"))


@pytest.mark.parametrize(
    "case",
    [
        {"must": ["60|sixty"]},
        {"not": ["90"]},
        {"due": {"appeal": "2027-01-30"}},
        {"replies_in": "es"},
    ],
)
def test_the_judge_cannot_overrule_a_fact(case):
    """Dates, numbers and languages are settled by code, whatever the judge says."""
    assert not run.accepted(judged(case, "You have 90 days", "acceptable"))


def test_held_out_questions_stay_apart():
    """A question used for tuning can't also be a fair test."""
    tuned, held = (
        {case["q"] for case in yaml.safe_load((ROOT / "evals" / name).read_text())}
        for name in ("questions.yaml", "held_out.yaml")
    )
    assert not tuned & held
    assert 10 <= len(held) <= 20


def test_proactive_held_out_cases_stay_apart():
    """The same, for the cases about heads-ups and jobs."""
    tuned, held = (
        {case["q"] for case in yaml.safe_load((ROOT / "evals" / name).read_text())}
        for name in ("proactive.yaml", "proactive_held_out.yaml")
    )
    assert held and not tuned & held


def test_phoenix_gets_the_failure_and_the_ruling():
    """A failed case must arrive as a failure, with the judge's reason beside it."""
    row = judged({"must": ["any time"]}, "Whenever you like", "acceptable")
    code, judge = to_phoenix.verdicts(row)
    assert (code["result"]["label"], code["result"]["score"]) == ("fail", 0)
    assert "any time" in code["result"]["explanation"]
    assert judge["result"]["label"] == "acceptable"
    passed = to_phoenix.verdicts(run.row("q", 1, run.grade({"must": ["may"]}, answer("May")), None))
    assert [v["result"]["label"] for v in passed] == ["pass"]


def saved(**suites) -> dict:
    """A saved run in which every suite has one passing case, with some suites replaced."""
    good = {**run.row("Ride?", 2.0, [], answer("Call").model_dump(mode="json")), "cost": 0.004}
    return {name: [good] for name in report.SUITES} | suites


def test_the_report_counts_what_the_judge_accepts():
    """The two scores stay apart, and every failure is listed."""
    worded = judged({"must": ["any time"]}, "Whenever | you like", "acceptable") | {"cost": 0.05}
    text = report.page(saved(held_out=[worded, *saved()["questions"]]), datetime(2026, 12, 24))
    assert "| Questions never used for tuning (`held_out`) | 2 | 1 | 2 |" in text
    assert "| `held_out` | q |" in text and "| acceptable |" in text
    assert "One run on December 24, 2026." in text
    assert "| Cost of an answer, in US cents | 0.40 | 5.00 | 5.00 | 1.93 |" in text


def test_the_report_says_when_nothing_failed_or_was_left_unchecked():
    """An answer without the sentence check must not hide in an average."""
    assert "Nothing failed" in report.page(saved(), datetime(2026, 12, 24))
    lost = saved()["questions"][0]
    lost = lost | {"answer": {**lost["answer"], "support": "quotes_only"}}
    text = report.page(saved(questions=[lost]), datetime(2026, 12, 24))
    assert "could not be compared with their quotes: 1 of 2." in text


def test_a_partial_run_makes_no_report(tmp_path, monkeypatch, capsys):
    """It would look like a whole one."""
    path = tmp_path / "20261224-200000.json"
    path.write_text(json.dumps({"held_out": saved()["held_out"]}))
    monkeypatch.setattr(report, "PAGE", tmp_path / "page.md")
    monkeypatch.setattr(sys, "argv", ["report.py", str(path)])
    assert report.main() == 1 and "Run every suite" in capsys.readouterr().out
    assert not (tmp_path / "page.md").exists()


@pytest.mark.parametrize(
    ("case", "status", "page", "expected"),
    [
        ({"page": [1]}, "answered", 1, {"right_page": True, "wrongly_unknown": False}),
        ({"page": [1]}, "answered", 2, {"right_page": False, "wrongly_unknown": False}),
        ({"page": [1]}, "not_in_handbook", None, {"right_page": False, "wrongly_unknown": True}),
        ({"status": ["not_in_handbook"]}, "not_in_handbook", None, {"said_unknown": True}),
        ({"status": ["not_in_handbook"]}, "answered", 1, {"said_unknown": False}),
        # Either reply is right here, so the case says nothing about knowing when not to answer.
        ({"status": ["answered", "not_in_handbook"]}, "answered", 1, {}),
        ({"page": [1], "table": True}, "answered", 1, {"table": True}),
    ],
)
def test_each_skill_is_measured_apart(case, status, page, expected):
    """One score for everything could hide that Nora guesses, or cites the wrong page."""
    cited = [Citation(page=page, pdf_page=page, section="", quote="x")] if page else []
    given = answer("x").model_copy(update={"status": status, "citations": cited})
    found = run.measures(case, given)
    assert {name: found.get(name) for name in expected} == expected
    if not expected:
        assert not found


def test_the_report_shows_every_skill_with_its_sample():
    """Each score says how many cases are behind it, and the judge's opinion stays apart."""
    row = saved()["held_out"][0]
    rows = [
        row | {"measures": {"right_page": True, "wrongly_unknown": False}},
        row | {"measures": {"said_unknown": False}, "wrong": ["status answered"]},
        row | {"measures": {"table": True}, "quotes": {"supported": True, "reason": ""}},
        row | {"quotes": {"supported": False, "reason": "The page says 60."}},
        row | {"quotes": {"supported": None, "reason": "TimeoutError()"}},
    ]
    text = report.page(saved(held_out=rows), datetime(2026, 12, 24))
    assert "| `held_out` | 1 of 1 | 0 of 1 | 0 of 1 | 1 of 1 |" in text
    assert "| `held_out` | 1 of 2 (1 could not be judged) |" in text
    assert "- `held_out`, Ride?: The page says 60." in text


def test_the_report_keeps_scans_apart():
    """A good score on clean PDFs must not hide a bad one on scans of them."""
    row = saved()["hard_uploads"][0]
    rows = [
        row | {"case": "prices: How much?"},
        row | {"case": "prices_scan: How much?", "wrong": ["missing"]},
    ]
    assert "| prices | 1 of 1 | 0 of 1 |" in report.scans_apart(rows)


def test_untuned_questions_stay_apart():
    """None of the new files may share a question with one that was used for tuning."""
    folder = ROOT / "evals"
    files = ("questions.yaml", "uploads.yaml", "unknown.yaml", "hard_uploads.yaml")
    tuned, more, unknown, hard = (
        {case["q"] for case in yaml.safe_load((folder / name).read_text())} for name in files
    )
    assert not (tuned | more) & (unknown | hard)
