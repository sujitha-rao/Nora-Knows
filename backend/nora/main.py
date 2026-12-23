"""The HTTP API. Run: uvicorn nora.main:app"""

import logging
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from nora import web
from nora.answers.engine import AnswerEngine
from nora.answers.schemas import Answer, AskRequest, Turn
from nora.config import Settings, get_settings
from nora.deadlines import DeadlineCard, DeadlineError, LetterType, calculate, today_in
from nora.handbook.ingest import ingest
from nora.handbook.models import Handbook
from nora.letters.reader import LetterReader, LetterReading
from nora.live.broker import LiveBroker
from nora.openai_client import AssistantError, make_client

log = logging.getLogger(__name__)

NO_KEY = "Nora needs an OpenAI key. Add OPENAI_API_KEY to the .env file, then restart."


class DeadlineRequest(BaseModel):
    letter_type: LetterType
    letter_date: date
    waiver_services: bool = False


class LetterResult(BaseModel):
    letter: LetterReading
    deadlines: DeadlineCard | None = None
    problem: str | None = None


class LiveRequest(BaseModel):
    sdp: str = Field(min_length=10, max_length=64_000)
    history: list[Turn] = Field(default_factory=list, max_length=12)


def load_handbook(settings: Settings) -> Handbook:
    if settings.handbook_json.exists():
        return Handbook.load(settings.handbook_json)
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
        handbook = load_handbook(settings)
        openai_client = client or make_client(settings)
        app.state.handbook = handbook
        app.state.engine = app.state.reader = app.state.broker = None
        if openai_client:
            app.state.engine = AnswerEngine(openai_client, handbook, settings)
            app.state.reader = LetterReader(openai_client, settings)
            app.state.broker = LiveBroker(openai_client, settings)
        else:
            log.warning("no_openai_key")
        yield
        if app.state.broker:
            await app.state.broker.shutdown()

    app = FastAPI(title="Nora Knows", lifespan=lifespan, docs_url=None, redoc_url=None)
    web.install(app, settings)

    @app.exception_handler(AssistantError)
    async def assistant_error(_: Request, error: AssistantError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, error.status)

    def service(name: str):
        def get(request: Request):
            found = getattr(request.app.state, name)
            if found is None:
                raise HTTPException(503, NO_KEY)
            return found

        return Depends(get)

    ask_limit = Depends(web.RateLimiter(settings.asks_per_minute, 60))
    letter_limit = Depends(web.RateLimiter(settings.letters_per_minute, 60))
    live_limit = Depends(web.RateLimiter(settings.live_starts_per_hour, 3600))

    @app.get("/api/health")
    async def health(request: Request) -> dict:
        return {
            "ready": request.app.state.engine is not None,
            "pages": len(request.app.state.handbook.pages),
            "handbook": request.app.state.handbook.title,
        }

    @app.get("/api/handbook.pdf")
    async def handbook_pdf() -> FileResponse:
        if not settings.handbook_pdf.exists():
            raise HTTPException(404, "The handbook PDF is not installed.")
        return FileResponse(settings.handbook_pdf, media_type="application/pdf")

    @app.post("/api/ask", dependencies=[ask_limit])
    async def ask(body: AskRequest, engine: Annotated[AnswerEngine, service("engine")]) -> Answer:
        return await engine.ask(body.question.strip(), body.history)

    @app.post("/api/deadlines")
    async def deadlines(body: DeadlineRequest) -> DeadlineCard:
        try:
            return calculate(
                body.letter_type,
                body.letter_date,
                today_in(settings.timezone),
                body.waiver_services,
            )
        except DeadlineError as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/api/letter", dependencies=[letter_limit])
    async def letter(
        photo: Annotated[UploadFile, File()], reader: Annotated[LetterReader, service("reader")]
    ) -> LetterResult:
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
        return await broker.start(body.sdp, body.history)

    if settings.frontend_dist.exists():
        app.mount("/", StaticFiles(directory=settings.frontend_dist, html=True), name="site")
    return app


app = create_app()
