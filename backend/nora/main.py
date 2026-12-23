"""The HTTP API. Run: uvicorn nora.main:app"""

import json
import logging
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from nora import web
from nora.answers.engine import AnswerEngine
from nora.answers.schemas import Answer, AskRequest, Language, Turn
from nora.appeals import AppealLetter, AppealRequest, AppealWriter
from nora.config import Settings, get_settings
from nora.deadlines import DeadlineCard, DeadlineError, LetterType, calculate, today_in
from nora.handbook.ingest import ingest
from nora.handbook.models import FORMAT, Handbook, Section
from nora.letters.reader import LetterReader, LetterReading
from nora.live.broker import LiveBroker
from nora.openai_client import AssistantError, make_client

log = logging.getLogger(__name__)

# Raise this with API_VERSION in frontend/src/lib/api.ts whenever a request or reply changes.
# The page refuses to work with a server of another version, instead of giving wrong answers.
API_VERSION = 3

NO_KEY = "Nora needs an OpenAI key. Add OPENAI_API_KEY to the .env file, then restart."


class DeadlineRequest(BaseModel):
    """A letter's type and date, as chosen or corrected on screen."""

    model_config = ConfigDict(extra="forbid")
    letter_type: LetterType
    letter_date: date
    waiver_services: bool = False


class LetterResult(BaseModel):
    """What a letter says, with its due dates or the reason there are none."""

    letter: LetterReading
    deadlines: DeadlineCard | None = None
    problem: str | None = None


class LiveRequest(BaseModel):
    """The browser's WebRTC offer, and the conversation so far."""

    model_config = ConfigDict(extra="forbid")
    sdp: str = Field(min_length=10, max_length=64_000)
    history: list[Turn] = Field(default_factory=list, max_length=12)
    language: Language | None = None


def load_handbook(settings: Settings) -> Handbook:
    """Use the saved handbook, or read the PDF again if it is missing or in an older format."""
    if settings.handbook_json.exists():
        saved = json.loads(settings.handbook_json.read_text(encoding="utf-8"))
        if saved.get("format") == FORMAT:
            return Handbook.model_validate(saved)
        log.info("handbook_rebuilt reason=older_format")
    return ingest(settings.handbook_pdf, settings.chart_transcripts)


def create_app(settings: Settings | None = None, client=None) -> FastAPI:
    """Build the app. Tests pass their own settings and a stand-in OpenAI client."""
    settings = settings or get_settings()
    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    logging.getLogger("httpx2").setLevel(logging.WARNING)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Load everything once at the start, and close live sessions at the end."""
        handbook = load_handbook(settings)
        openai_client = client or make_client(settings)
        app.state.handbook = handbook
        app.state.engine = app.state.reader = None
        app.state.broker = app.state.writer = None
        if openai_client:
            app.state.engine = AnswerEngine(openai_client, handbook, settings)
            app.state.reader = LetterReader(openai_client, settings)
            app.state.broker = LiveBroker(openai_client, settings)
            app.state.writer = AppealWriter(openai_client, settings)
        else:
            log.warning("no_openai_key")
        yield
        if app.state.broker:
            await app.state.broker.shutdown()

    app = FastAPI(title="Nora Knows", lifespan=lifespan, docs_url=None, redoc_url=None)
    web.install(app, settings)

    @app.exception_handler(AssistantError)
    async def assistant_error(_: Request, error: AssistantError) -> JSONResponse:
        """Show our own plain error messages to the member."""
        return JSONResponse({"detail": str(error)}, error.status)

    def service(name: str):
        """Give a route one of the services above, or explain that the key is missing."""

        def get(request: Request):
            found = getattr(request.app.state, name)
            if found is None:
                raise HTTPException(503, NO_KEY)
            return found

        return Depends(get)

    # Each limit counts requests per visitor, to protect the key owner's bill.
    ask_limit = Depends(web.RateLimiter(settings.asks_per_minute, 60))
    letter_limit = Depends(web.RateLimiter(settings.letters_per_minute, 60))
    live_limit = Depends(web.RateLimiter(settings.live_starts_per_hour, 3600))

    @app.get("/api/health")
    async def health(request: Request) -> dict:
        """Is Nora ready, and which version is she? The page checks this first."""
        return {
            "version": API_VERSION,
            "ready": request.app.state.engine is not None,
            "pages": len(request.app.state.handbook.pages),
            "handbook": request.app.state.handbook.title,
        }

    @app.get("/api/handbook.pdf")
    async def handbook_pdf() -> FileResponse:
        """The original PDF, which the browser draws."""
        if not settings.handbook_pdf.exists():
            raise HTTPException(404, "The handbook PDF is not installed.")
        return FileResponse(settings.handbook_pdf, media_type="application/pdf")

    @app.get("/api/handbook/sections")
    async def sections(request: Request) -> list[Section]:
        """The headings for the drop-down list."""
        return request.app.state.handbook.sections

    @app.post("/api/ask", dependencies=[ask_limit])
    async def ask(body: AskRequest, engine: Annotated[AnswerEngine, service("engine")]) -> Answer:
        """Answer a typed or spoken question, about highlighted words if there are any."""
        return await engine.ask(body.question.strip(), body.history, body.passage, body.language)

    @app.post("/api/deadlines")
    async def deadlines(body: DeadlineRequest) -> DeadlineCard:
        """Work out due dates again after the member corrects the date or type."""
        try:
            return calculate(
                body.letter_type,
                body.letter_date,
                today_in(settings.timezone),
                body.waiver_services,
            )
        except DeadlineError as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/api/appeal", dependencies=[ask_limit])
    async def appeal(
        body: AppealRequest, writer: Annotated[AppealWriter, service("writer")]
    ) -> AppealLetter:
        """Draft an appeal letter. The member checks it and sends it themselves."""
        return await writer.write(body, today_in(settings.timezone))

    @app.post("/api/letter", dependencies=[letter_limit])
    async def letter(
        photo: Annotated[UploadFile, File()], reader: Annotated[LetterReader, service("reader")]
    ) -> LetterResult:
        """Read a photographed letter and work out its due dates."""
        # Read one byte past the limit, so an oversized photo is noticed but never fully loaded.
        data = await photo.read(settings.max_image_bytes + 1)
        if len(data) > settings.max_image_bytes:
            raise HTTPException(413, "That photo is too large. Please use one under 8 MB.")
        reading = await reader.read(data)
        if not (reading.letter_type and reading.letter_date):
            return LetterResult(letter=reading)
        try:
            card = calculate(
                reading.letter_type,
                reading.letter_date,
                today_in(settings.timezone),
                reading.waiver_services,
            )
            return LetterResult(letter=reading, deadlines=card)
        except DeadlineError as error:
            return LetterResult(letter=reading, problem=str(error))

    @app.post("/api/live", dependencies=[live_limit])
    async def live(body: LiveRequest, broker: Annotated[LiveBroker, service("broker")]) -> dict:
        """Start a voice and camera session."""
        return await broker.start(body.sdp, body.history, body.language)

    # Last, because it answers every path the routes above did not.
    if settings.frontend_dist.exists():
        app.mount("/", StaticFiles(directory=settings.frontend_dist, html=True), name="site")
    return app


app = create_app()
