"""Shared fixtures. No test here calls OpenAI."""

import re
import zlib
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from nora.answers.schemas import ModelAnswer
from nora.answers.support import ClaimReport, SupportReport
from nora.config import ROOT, Settings
from nora.handbook.ingest import ingest
from nora.handbook.models import Handbook
from nora.main import create_app
from nora.sessions import SignIn
from reportlab.pdfgen import canvas

from tests.scripted import ScriptedAgent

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
        """Begin a page with its number and title."""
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
        """Start with empty queues and nothing recorded."""
        self.queue: list = []
        self.requests: list[dict] = []
        # The check of each sentence is kept apart. It finds nothing wrong unless a test says so.
        self.support_queue: list = []
        self.support_requests: list[dict] = []
        # What kinds of fact an answer states. Asked for only when the check above can't run.
        self.claims: list | Exception = ["deadline"]
        self.claim_requests: list[dict] = []
        self.live_requests: list[dict] = []
        self.responses = SimpleNamespace(parse=self._parse)
        self.live = SimpleNamespace(create=self._live)
        self.embeddings = SimpleNamespace(create=self._embed)
        self.embedded: list[list[str]] = []
        self.no_meanings: Exception | None = None  # raised instead of giving meanings

    async def _parse(self, **request):
        """Give the next queued reply, and record the request."""
        if request.get("text_format") is SupportReport:
            self.support_requests.append(request)
            report = self.support_queue.pop(0) if self.support_queue else SupportReport(checks=[])
            if isinstance(report, Exception):
                raise report
            return SimpleNamespace(output_parsed=report, usage=None, status="completed")
        if request.get("text_format") is ClaimReport:
            self.claim_requests.append(request)
            if isinstance(self.claims, Exception):
                raise self.claims
            found = ClaimReport(claims=self.claims)
            return SimpleNamespace(output_parsed=found, usage=None, status="completed")
        self.requests.append({**request, "input": list(request["input"])})
        result = self.queue.pop(0)
        if isinstance(result, Exception):
            raise result
        if hasattr(result, "output"):  # a whole reply, as the web search needs
            return result
        return SimpleNamespace(output_parsed=result, usage=None, status="completed")

    async def _embed(self, *, model, input, dimensions):
        """Give texts that share words close numbers, which is enough for a test."""
        self.embedded.append(input)
        if self.no_meanings:
            raise self.no_meanings
        found = []
        for text in input:
            numbers = [0.0] * dimensions
            for word in re.findall(r"\w+", text.lower()):
                numbers[zlib.crc32(word.encode()) % dimensions] = 1.0
            size = sum(numbers) ** 0.5 or 1.0
            found.append(SimpleNamespace(embedding=[number / size for number in numbers]))
        usage = SimpleNamespace(prompt_tokens=10 * len(input))
        return SimpleNamespace(data=found, usage=usage)

    async def _live(self, **request):
        """Pretend to open a live call."""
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
        users_file=tmp_path / "users.json",
        early_check=False,  # the stand-in replies all at once. test_early.py covers the rest
        load_early=False,  # it would use up a queued reply. test_speed.py covers it
    )


@pytest.fixture(autouse=True)
def quick_passwords(monkeypatch):
    """The real cost is for guessers. Tests sign in hundreds of times."""
    monkeypatch.setattr("nora.users.SCRYPT_N", 2**14)
    monkeypatch.setattr("nora.users.SCRYPT_P", 1)


@pytest.fixture
def agent():
    """A stand-in for the agent's model. Queue the calls it should make."""
    return ScriptedAgent()


def sign_in(client: TestClient, name: str = "demo", password: str = "demo", **more) -> dict:
    """Sign a test browser in, as the page does."""
    body = SignIn(username=name, password=password, **more).model_dump()
    reply = client.post("/api/session", json=body)
    assert reply.status_code == 200, reply.text
    return reply.json()


@pytest.fixture
def api(settings, fake_openai, agent, monkeypatch):
    """A running copy of the API that uses the made-up handbook, with the demo account signed in."""
    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    with TestClient(create_app(settings, fake_openai, agent)) as client:
        sign_in(client)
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
        "event": None,
        "job": None,
        "web_query": None,
        "may_keep_service": False,
        "follow_ups": [],
    }
    fields = {**base, **changes}
    # Fill in what most tests don't care about.
    fields["citations"] = [{"ages": [], **c} for c in fields["citations"]]
    if fields["letter"]:
        fields["letter"] = {"date_is_stated": True, "someone_else": False, **fields["letter"]}
    if fields["event"]:
        none = {"date": None, "date_is_stated": False, "child_age": None}
        fields["event"] = {**none, **fields["event"]}
    return ModelAnswer.model_validate(fields)
