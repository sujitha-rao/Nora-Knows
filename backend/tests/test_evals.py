"""The accuracy check's own rules. Nothing here calls OpenAI."""

import sys

import pytest
import yaml
from nora.answers.schemas import Answer
from nora.config import ROOT

sys.path.insert(0, str(ROOT / "evals"))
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
