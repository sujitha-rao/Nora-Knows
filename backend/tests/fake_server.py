"""The real app with a scripted stand-in for OpenAI. Used by the browser tests.

Set NORA_E2E_REAL_HANDBOOK=1 to use data/handbook.pdf instead of the sample.
"""

import os
import tempfile
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import uvicorn
from nora.answers.schemas import ModelAnswer
from nora.appeals import ModelReason
from nora.config import Settings
from nora.deadlines import RULES, long_date, today_in
from nora.handbook.ingest import ingest
from nora.letters.reader import ModelLetter
from nora.main import create_app

from tests import sample_handbook

PORT = int(os.environ.get("NORA_E2E_PORT", 8123))


RIDE = "at least two (2) business days in advance"
APPEAL = next(rule for rule in RULES if rule.key == "appeal")


def cite(page: int, quote: str, ages: list[int] | None = None) -> dict:
    """A citation as the model gives it."""
    return {"page": page, "quote": quote, "ages": ages or []}


def scripted_answer(question: str) -> ModelAnswer:
    """Pick a fixed reply from a word in the question."""
    text = question.lower()
    base = {
        "status": "answered",
        "language": "en",
        "citations": [],
        "letter": None,
        "follow_ups": [],
    }
    if "summar" in text:
        base |= {
            "answer": "- Rides are free.\n- Call two business days ahead [1].",
            "citations": [cite(34, RIDE)],
        }
    elif "ride" in text:
        base |= {
            "answer": "Rides to appointments are free. Call Member Services at least two "
            "business days before your visit [1].",
            "citations": [cite(34, RIDE)],
            "follow_ups": ["Can I bring someone with me?"],
        }
    elif "chest" in text:
        base |= {"status": "emergency", "answer": "Call 911 now."}
    elif "both" in text:  # two places on two pages
        base |= {
            "answer": "Call two business days ahead for a ride [1]. You have 60 days to appeal "
            "[2]. Questions? Call 1-866-329-4701.",
            "citations": [cite(34, RIDE), cite(APPEAL.page, APPEAL.quote)],
        }
    elif "chart" in text:
        base |= {
            "answer": "At 7, your child needs a vision check [1].",
            "citations": [cite(24, "At age 7 years: Vision.", [7])],
        }
    elif "long" in text:
        lines = "\n".join(f"- Line {'x' * n}" for n in range(60))
        base |= {"answer": f"{lines} [1]", "citations": [cite(34, RIDE)]}
    else:
        base |= {
            "status": "not_in_handbook",
            "answer": "The handbook doesn't cover that.",
        }
    return ModelAnswer.model_validate(base)


class ScriptedOpenAI:
    """Gives the same letter and answers every time, so browser tests are repeatable."""

    def __init__(self, today):
        self._letter_date = today - timedelta(days=8)
        self.responses = SimpleNamespace(parse=self._parse)

    async def _parse(self, *, text_format, input, **_):
        if text_format is ModelLetter:
            result = ModelLetter(
                readable=True,
                letter_type="adverse_benefit_determination",
                letter_date=self._letter_date.isoformat(),
                date_as_printed=long_date(self._letter_date),
                decision="The plan stopped your physical therapy.",
                to_do=None,
                favorable=False,
                waiver_services=False,
                asks_for_money=False,
            )
        elif text_format is ModelReason:
            crisis = "end my life" in input[-1]["content"]
            result = ModelReason(
                crisis=crisis,
                number_words=[],
                service=None,
                paragraph=None if crisis else "My doctor says I still need this care.",
            )
        else:
            result = scripted_answer(input[-1]["content"])
        return SimpleNamespace(output_parsed=result, usage=None, status="completed")


def main() -> None:
    """Serve the built page and the real API on the test port."""
    folder = Path(tempfile.mkdtemp())
    settings = Settings(
        _env_file=None,
        allowed_origins=[f"http://127.0.0.1:{PORT}"],
        # Every test comes from one address, so the real limits would stop them.
        asks_per_minute=1000,
        letters_per_minute=1000,
        live_starts_per_hour=1000,
        sign_ins_per_minute=1000,
        access_code=os.environ.get("NORA_E2E_CODE", ""),
    )
    if not os.environ.get("NORA_E2E_REAL_HANDBOOK"):
        settings.handbook_pdf = sample_handbook.write(folder / "handbook.pdf")
        settings.handbook_json = folder / "handbook.json"
        settings.chart_transcripts = sample_handbook.write_transcripts(
            settings.handbook_pdf, folder / "charts.json"
        )
        handbook = ingest(settings.handbook_pdf, settings.chart_transcripts)
        settings.handbook_json.write_text(handbook.model_dump_json())
    app = create_app(settings, ScriptedOpenAI(today_in(settings.timezone)))
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
