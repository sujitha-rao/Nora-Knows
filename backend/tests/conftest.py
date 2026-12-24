"""Shared fixtures. No test here calls OpenAI."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from nora.answers.schemas import ModelAnswer
from nora.config import ROOT, Settings
from nora.handbook.ingest import ingest
from nora.handbook.models import Handbook
from nora.main import create_app
from reportlab.pdfgen import canvas

REAL_PDF = ROOT / "data" / "handbook.pdf"
TRANSCRIPTS = ROOT / "data" / "chart_transcripts.json"


@pytest.fixture(scope="session")
def small_pdf(tmp_path_factory):
    """A made-up three-page handbook: a cover, a normal page and a two-column page."""
    path = tmp_path_factory.mktemp("pdf") / "small.pdf"
    page = canvas.Canvas(str(path))
    page.setFont("Helvetica-Bold", 30)
    page.drawString(72, 700, "Sample Plan")
    page.showPage()

    def start(number, title):
        page.setFont("Helvetica", 12)
        page.drawString(300, 800, str(number))
        page.setFont("Helvetica-Bold", 22)
        page.drawString(72, 750, title)
        page.setFont("Helvetica", 12)

    start(1, "Rides")
    page.drawString(72, 700, "Call 1-800-555-0100 at least two business days")
    page.drawString(72, 685, "before your visit. You get a $25 monthly allowance.")
    page.showPage()
    start(2, "Babies")
    for i, line in enumerate(
        ["Add your baby to your", "medical card within", "45 days of birth.", "Call us for help."]
    ):
        page.drawString(72, 700 - 15 * i, line)
    for i, line in enumerate(
        ["Apply for a new", "medical card within", "45 days of birth.", "Call us for help."]
    ):
        page.drawString(340, 700 - 15 * i, line)
    page.showPage()
    page.save()
    return path


@pytest.fixture(scope="session")
def small_handbook(small_pdf) -> Handbook:
    """The made-up PDF, already read into pages."""
    return ingest(small_pdf)


@pytest.fixture(scope="session")
def real_handbook() -> Handbook:
    """Aetna's own handbook. Tests that need it are skipped where it isn't installed."""
    if not REAL_PDF.exists():
        pytest.skip("data/handbook.pdf is not installed")
    return ingest(REAL_PDF, TRANSCRIPTS)


class FakeOpenAI:
    """Returns queued results and records what it was sent."""

    def __init__(self):
        self.queue: list = []
        self.requests: list[dict] = []
        self.live_requests: list[dict] = []
        self.responses = SimpleNamespace(parse=self._parse)
        self.live = SimpleNamespace(create=self._live)

    async def _parse(self, **request):
        self.requests.append({**request, "input": list(request["input"])})
        result = self.queue.pop(0)
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(output_parsed=result, usage=None, status="completed")

    async def _live(self, **request):
        self.live_requests.append(request)
        return SimpleNamespace(
            session=SimpleNamespace(id="live_test"), transport=SimpleNamespace(sdp="v=0 answer")
        )


@pytest.fixture
def fake_openai():
    """A stand-in for OpenAI. Queue the replies it should give."""
    return FakeOpenAI()


@pytest.fixture
def settings(small_pdf, tmp_path):
    """Settings that ignore the developer's own .env file."""
    return Settings(
        _env_file=None,
        handbook_pdf=small_pdf,
        handbook_json=tmp_path / "missing.json",
        chart_transcripts=tmp_path / "none.json",
        frontend_dist=tmp_path / "no-site",
    )


@pytest.fixture
def api(settings, fake_openai, monkeypatch):
    """A running copy of the API that uses the made-up handbook."""
    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    with TestClient(create_app(settings, fake_openai)) as client:
        yield client


def draft(**changes) -> ModelAnswer:
    """A model reply that passes every check, with any fields changed."""
    base = {
        "status": "answered",
        "answer": "Call 1-800-555-0100 two business days ahead.",
        "citations": [
            {"page": 1, "quote": "at least two business days before your visit"},
        ],
        "language": "en",
        "letter": None,
        "follow_ups": [],
    }
    fields = {**base, **changes}
    # Fill in what most tests don't care about.
    fields["citations"] = [{"ages": [], **c} for c in fields["citations"]]
    if fields["letter"]:
        fields["letter"] = {"date_is_stated": True, "someone_else": False, **fields["letter"]}
    return ModelAnswer.model_validate(fields)
