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
from nora.deadlines import long_date, today_in
from nora.handbook.ingest import ingest
from nora.letters.reader import ModelLetter
from nora.main import create_app

from tests import sample_handbook

PORT = 8123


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
            "answer": "- Rides are free.\n- Call two business days ahead.",
            "citations": [{"page": 34, "quote": "at least two (2) business days in advance"}],
        }
    elif "ride" in text:
        base |= {
            "answer": "Rides to appointments are free. Call Member Services at least two "
            "business days before your visit.",
            "citations": [{"page": 34, "quote": "at least two (2) business days in advance"}],
            "follow_ups": ["Can I bring someone with me?"],
        }
    elif "chest" in text:
        base |= {"status": "emergency", "answer": "Call 911 now."}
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
                waiver_services=False,
            )
        elif text_format is ModelReason:
            result = ModelReason(paragraph="My doctor says I still need this care.")
        else:
            result = scripted_answer(input[-1]["content"])
        return SimpleNamespace(output_parsed=result, usage=None, status="completed")


def main() -> None:
    """Serve the built page and the real API on the test port."""
    folder = Path(tempfile.mkdtemp())
    settings = Settings(_env_file=None, allowed_origins=[f"http://127.0.0.1:{PORT}"])
    if not os.environ.get("NORA_E2E_REAL_HANDBOOK"):
        settings.handbook_pdf = sample_handbook.write(folder / "handbook.pdf")
        settings.handbook_json = folder / "handbook.json"
        settings.handbook_json.write_text(ingest(settings.handbook_pdf).model_dump_json())
    app = create_app(settings, ScriptedOpenAI(today_in(settings.timezone)))
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
