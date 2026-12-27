"""The HTTP API. Run: uvicorn nora.main:app"""

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from nora import tracing, web
from nora.agent.job import JobReply, JobRequest, JobStep
from nora.agent.runner import JobRunner
from nora.answers.engine import AnswerEngine
from nora.answers.schemas import Answer, AskRequest, Language, MemberLetter, Passage, Turn
from nora.appeals import AppealLetter, AppealRequest, AppealWriter
from nora.config import Settings, get_settings
from nora.deadlines import (
    COUNTED_FROM_RECEIPT,
    DeadlineCard,
    DeadlineError,
    LetterType,
    calculate,
    today_in,
)
from nora.documents.engine import DocumentEngine
from nora.documents.limits import GONE, NOT_ALLOWED, SWITCHED_OFF, Limits, Refused
from nora.documents.reader import Reader
from nora.documents.scans import ScanReader
from nora.documents.store import Documents
from nora.documents.worker import is_pdf
from nora.handbook.ingest import ingest
from nora.handbook.models import FORMAT, Handbook, Picture, Section
from nora.letters.reader import LetterReader, LetterReading
from nora.live.broker import LiveBroker
from nora.openai_client import AssistantError, check_models, make_client
from nora.sessions import Sessions, SessionState, SignIn, refuse_if_open
from nora.spending import Budget, Share
from nora.users import UsersError, for_settings
from nora.websearch import WebRequest, WebResult, WebSearch

log = logging.getLogger(__name__)

# Raise this with API_VERSION in frontend/src/lib/api.ts whenever a request or reply changes.
# The page refuses to work with a server of another version, instead of giving wrong answers.
API_VERSION = 14
STEPS = "application/x-ndjson"  # one JSON object to a line, while the work goes on

NO_KEY = "Nora needs an OpenAI key. Add OPENAI_API_KEY to the .env file, then restart."


class DeadlineRequest(BaseModel):
    """A letter's type and date, as chosen or corrected on screen."""

    model_config = ConfigDict(extra="forbid")
    letter_type: LetterType
    letter_date: date | None = None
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
    letter: MemberLetter | None = None


class ScannedPage(BaseModel):
    """A page that was read from a picture, with its words for the word search."""

    page: int
    lines: list[str]


class DocumentInfo(BaseModel):
    """An uploaded PDF, once its words have been read."""

    id: str
    pages: int
    sections: list[Section]
    pictures: list[int]  # pages with no words to read
    scans: list[ScannedPage] = []
    jumbled: list[int] = []  # pages whose words may be in the wrong order


class UploadStep(BaseModel):
    """How far the reading of a PDF has come."""

    doing: Literal["pages", "pictures", "search"]
    done: int
    of: int


class DocumentQuestion(BaseModel):
    """A question about an uploaded PDF, with what was said about it before."""

    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=12)
    passage: Passage | None = None
    language: Language | None = None


class EndRequest(BaseModel):
    """A call the member gave up on before it connected."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=200)


class PagePicture(Picture):
    """A picture in the handbook, where it is, and what it says."""

    pdf_page: int


class CallReport(BaseModel):
    """What the browser measured about a finished voice call. Numbers only, never any words."""

    model_config = ConfigDict(extra="forbid")
    seconds: float = Field(ge=0, le=7200)
    camera_seconds: float = Field(default=0, ge=0, le=7200)
    ended_by: Literal["member", "time_limit", "content", "connection_lost", "closed"]
    tool_calls: int = Field(default=0, ge=0, le=1000)
    # Tokens used by the helper model that chooses tools.
    input_tokens: int = Field(default=0, ge=0, le=10_000_000)
    cached_tokens: int = Field(default=0, ge=0, le=10_000_000)
    cache_write_tokens: int = Field(default=0, ge=0, le=10_000_000)
    output_tokens: int = Field(default=0, ge=0, le=10_000_000)
    reasoning_tokens: int = Field(default=0, ge=0, le=10_000_000)


async def stream(work: Callable) -> AsyncIterator[str]:
    """Send the steps of some work as they happen, one JSON object to a line, and how it ended.

    When the page goes away or the member cancels, this is closed, and the job is stopped too.
    """
    lines: asyncio.Queue[dict | None] = asyncio.Queue()

    async def run() -> None:
        """Do the work, and put its result or a plain error last."""
        try:
            result: BaseModel = await work(
                lambda done: lines.put_nowait({"type": "step", "step": done.model_dump()})
            )
            lines.put_nowait({"type": "result", "result": result.model_dump(mode="json")})
        except AssistantError as error:
            lines.put_nowait({"type": "error", "detail": str(error)})
        except HTTPException as error:
            lines.put_nowait({"type": "error", "detail": error.detail, "status": error.status_code})
        except Exception as error:
            # An error's message can quote the member, so only its kind is logged.
            log.error("job_crashed type=%s", type(error).__name__)
            lines.put_nowait({"type": "error", "detail": web.SOMETHING_WRONG})
        finally:
            lines.put_nowait(None)

    task = asyncio.create_task(run())
    try:
        while (line := await lines.get()) is not None:
            yield json.dumps(line) + "\n"
    finally:
        task.cancel()


def load_handbook(settings: Settings) -> Handbook:
    """Use the saved handbook, or read the PDF again if it is missing or in an older format."""
    if settings.handbook_json.exists():
        saved = json.loads(settings.handbook_json.read_text(encoding="utf-8"))
        if saved.get("format") == FORMAT:
            return Handbook.model_validate(saved)
        log.info("handbook_rebuilt reason=older_format")
        handbook = ingest(settings.handbook_pdf, settings.chart_transcripts)
        _save_handbook(handbook, settings.handbook_json)
        return handbook
    return ingest(settings.handbook_pdf, settings.chart_transcripts)


def _save_handbook(handbook: Handbook, path: Path) -> None:
    """Replace the old file, so the next start doesn't read the PDF again."""
    # Another copy of Nora may be reading it, so it is swapped in one step.
    fresh = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        fresh.write_text(handbook.model_dump_json(indent=1), encoding="utf-8")
        fresh.replace(path)
    except OSError as error:  # a read-only folder only makes the next start slower
        log.warning("handbook_not_saved type=%s", type(error).__name__)


def create_app(settings: Settings | None = None, client=None, agent_model=None) -> FastAPI:
    """Build the app. Tests pass their own settings and stand-ins for OpenAI."""
    settings = settings or get_settings()
    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    logging.getLogger("httpx2").setLevel(logging.WARNING)

    async def report(openai_client) -> None:
        """Warn the owner about models their key can't use, before a member finds out."""
        for problem in await check_models(openai_client, settings):
            log.error(problem)

    documents = Documents(settings.pdf_idle_s)
    pdf_reader = Reader(
        Limits(
            settings.max_pdf_pages,
            settings.max_pdf_characters,
            settings.pdf_seconds,
            settings.max_scanned_pages,
            settings.pdf_all_seconds,
        )
    )

    loading: set[asyncio.Task] = set()  # kept here, because Python may drop a task nobody holds

    def load_early() -> None:
        """Get the handbook ready while the member types. Nobody waits for this."""
        if app.state.engine:
            task = asyncio.create_task(app.state.engine.load_handbook())
            loading.add(task)
            task.add_done_callback(loading.discard)

    async def forget_unused() -> None:
        """Every minute, forget the PDFs nobody has asked about for a while."""
        while True:
            await asyncio.sleep(60)
            documents.forget_old()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Load everything once at the start, and close live sessions at the end."""
        refuse_if_open(settings)
        tracing.start(settings)
        try:
            users.set_up()
            users.all()
        except (UsersError, OSError):
            log.error("users_file_unreadable path=%s", settings.users_file.name)
        handbook = load_handbook(settings)
        openai_client = client or make_client(settings)
        app.state.handbook = handbook
        app.state.engine = app.state.reader = None
        app.state.broker = app.state.writer = None
        app.state.jobs = app.state.websites = app.state.document_engine = None
        app.state.scan_reader = None
        if openai_client:
            budget = Budget(settings)  # one limit shared by every service
            app.state.engine = AnswerEngine(openai_client, handbook, settings, budget)
            app.state.reader = LetterReader(openai_client, settings, budget)
            app.state.broker = LiveBroker(openai_client, settings, budget)
            app.state.writer = AppealWriter(openai_client, settings, budget)
            app.state.jobs = JobRunner(
                openai_client,
                handbook,
                settings,
                app.state.engine,
                app.state.writer,
                budget,
                agent_model,
            )
            app.state.websites = WebSearch(openai_client, handbook, settings, budget)
            share = Share(budget, settings.uploads_budget_share, settings)
            app.state.document_engine = DocumentEngine(openai_client, settings, share)
            app.state.scan_reader = ScanReader(openai_client, settings, share)
        else:
            log.warning("no_openai_key")
        # In the background, so a slow connection doesn't delay the start.
        checking = (
            None if client or not openai_client else asyncio.create_task(report(openai_client))
        )
        forgetting = asyncio.create_task(forget_unused())
        yield
        forgetting.cancel()
        for task in loading:
            task.cancel()
        if checking:
            checking.cancel()
        if app.state.broker:
            await app.state.broker.shutdown()
        tracing.stop()

    app = FastAPI(title="Nora Knows", lifespan=lifespan, openapi_url=None)
    users = for_settings(settings)
    sessions = Sessions(settings, users)
    web.install(app, settings, sessions)

    @app.exception_handler(AssistantError)
    async def assistant_error(_: Request, error: AssistantError) -> JSONResponse:
        """Show our own plain error messages to the member."""
        return JSONResponse({"detail": str(error)}, error.status)

    def service(name: str):
        """Give a route one of the services above, or explain that the key is missing."""

        def get(request: Request):
            """The service, or an error that says the key is missing."""
            found = getattr(request.app.state, name)
            if found is None:
                raise HTTPException(503, NO_KEY)
            return found

        return Depends(get)

    # Each limit counts requests per visitor, to protect the key owner's bill.
    ask_limit = Depends(web.RateLimiter(settings.asks_per_minute, 60))
    letter_limit = Depends(web.RateLimiter(settings.letters_per_minute, 60))
    live_limit = Depends(web.RateLimiter(settings.live_starts_per_hour, 3600))
    sign_in_limit = Depends(web.RateLimiter(settings.sign_ins_per_minute, 60))
    job_limit = Depends(web.RateLimiter(settings.jobs_per_hour, 3600))
    web_limit = Depends(web.RateLimiter(settings.web_searches_per_hour, 3600))
    upload_limit = Depends(web.RateLimiter(settings.uploads_per_hour, 3600))
    ended_limit = Depends(web.RateLimiter(settings.live_starts_per_hour, 3600))

    @app.get("/api/health")
    async def health(request: Request) -> dict:
        """Is Nora ready, and which version is she? The page checks this first."""
        return {
            "version": API_VERSION,
            "ready": request.app.state.engine is not None,
            "pages": len(request.app.state.handbook.pages),
            "handbook": request.app.state.handbook.title,
        }

    def forget_waiting(request: Request) -> None:
        """Drop the paused jobs and offers of a browser that signs out or starts again."""
        for name in ("jobs", "websites"):
            if (service := getattr(request.app.state, name)) and (owner := sessions.owner(request)):
                service.forget(owner)

    def forget_documents(request: Request) -> None:
        """Drop the PDFs of a browser that signs out, or signs in as someone else."""
        if owner := sessions.owner(request):
            documents.drop(owner)

    def uploader(request: Request) -> str:
        """This browser's token, if its user may upload PDFs."""
        if not sessions.may_upload(sessions.user(request)):
            raise HTTPException(403, NOT_ALLOWED if sessions.uploads_on else SWITCHED_OFF)
        return sessions.owner(request)

    @app.get("/api/session")
    async def session(request: Request) -> SessionState:
        """Is this browser signed in, and does Nora need a code?"""
        user = sessions.user(request)
        if user:  # the page was opened again, perhaps after a long break
            load_early()
        return sessions.state(user)

    @app.post("/api/session", dependencies=[sign_in_limit])
    async def sign_in(body: SignIn, request: Request, response: Response) -> SessionState:
        """Sign in with a username and password, and the owner's code if there is one."""
        user = await sessions.check(body)
        forget_waiting(request)
        forget_documents(request)
        sessions.start(user, request, response)
        load_early()
        return sessions.state(user)

    @app.delete("/api/session")
    async def sign_out(request: Request, response: Response) -> SessionState:
        """Sign out. The page forgets the conversation, which was never kept here."""
        forget_waiting(request)
        forget_documents(request)
        sessions.end(request, response)
        return sessions.state(None)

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

    @app.get("/api/handbook/pictures")
    async def pictures(request: Request) -> list[PagePicture]:
        """The pictures a member can enlarge. Their words are for the word search too."""
        return [
            PagePicture(
                **picture.model_dump(exclude={"lines"}),
                pdf_page=page.pdf_page,
                lines=picture.lines or page.text.split("\n"),
            )
            for page in request.app.state.handbook.pages
            for picture in page.pictures
        ]

    @app.post("/api/ask", dependencies=[ask_limit])
    async def ask(
        body: AskRequest,
        request: Request,
        engine: Annotated[AnswerEngine, service("engine")],
        websites: Annotated[WebSearch, service("websites")],
    ) -> Answer:
        """Answer a typed or spoken question, about highlighted words if there are any."""
        answer = await engine.ask(
            body.question.strip(),
            body.history,
            body.passage,
            body.language,
            body.letter,
            body.heads_ups_shown,
        )
        answer.web = websites.offer(answer, sessions.owner(request))
        return answer

    @app.post("/api/web", dependencies=[web_limit])
    async def check_websites(
        body: WebRequest,
        request: Request,
        websites: Annotated[WebSearch, service("websites")],
    ) -> WebResult:
        """Search a few official websites with the words the member agreed to."""
        return await websites.search(body, sessions.owner(request), today_in(settings.timezone))

    def in_steps(work: Callable) -> StreamingResponse:
        """Send the progress of some work. Proxies are asked not to hold it back."""
        headers = {"X-Accel-Buffering": "no"}
        return StreamingResponse(stream(work), media_type=STEPS, headers=headers)

    @app.post("/api/job", dependencies=[job_limit])
    async def start_job(
        body: JobRequest, request: Request, jobs: Annotated[JobRunner, service("jobs")]
    ) -> StreamingResponse:
        """Start a job of several steps, such as an appeal."""
        owner = sessions.owner(request)

        def work(emit: Callable[[JobStep], None]):
            """Begin once the page is listening."""
            return jobs.start(body, owner, emit)

        return in_steps(work)

    @app.post("/api/job/reply", dependencies=[job_limit])
    async def reply_to_job(
        body: JobReply, request: Request, jobs: Annotated[JobRunner, service("jobs")]
    ) -> StreamingResponse:
        """Go on with a paused job after the member's yes, no or change."""
        owner = sessions.owner(request)

        def work(emit: Callable[[JobStep], None]):
            """Go on once the page is listening."""
            return jobs.reply(body, owner, emit)

        return in_steps(work)

    @app.delete("/api/job", status_code=204)
    async def forget_jobs(request: Request) -> None:
        """Forget anything still waiting, for a new conversation."""
        forget_waiting(request)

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
        request: Request,
        reader: Annotated[LetterReader, service("reader")],
        language: Language = Language.ENGLISH,
    ) -> LetterResult:
        """Read a letter, from a photo or a PDF, and work out its due dates."""
        # The file is the whole request, not a form, because forms write large files to the disk.
        data = await request.body()
        with tracing.step("Read a letter", "CHAIN"):
            if is_pdf(data):
                uploader(request)  # a PDF is riskier to open than a photo, so the same rule holds
                try:
                    drawings = await pdf_reader.draw(data, settings.max_letter_pages)
                except Refused as problem:
                    raise HTTPException(422, str(problem)) from problem
                reading = await reader.read_pages(drawings, language)
            elif len(data) > settings.max_image_bytes:
                raise HTTPException(413, web.TOO_LARGE)
            else:
                reading = await reader.read(data, language)
            # These count from the day the letter arrived, which only the member knows.
            received = reading.letter_type in COUNTED_FROM_RECEIPT
            if not reading.letter_type or reading.favorable:
                return LetterResult(letter=reading)
            if not reading.letter_date and not received:
                return LetterResult(letter=reading)
            try:
                card = calculate(
                    reading.letter_type,
                    None if received else reading.letter_date,
                    today_in(settings.timezone),
                    reading.waiver_services,
                )
                return LetterResult(letter=reading, deadlines=card)
            except DeadlineError as error:
                return LetterResult(letter=reading, problem=str(error))

    @app.post("/api/document", dependencies=[upload_limit], response_model=DocumentInfo)
    async def upload(request: Request, owner: Annotated[str, Depends(uploader)]):
        """Read an uploaded PDF. Only its words are kept, in memory, and never its name.

        A caller that accepts STEPS hears how it is going. Others get only the result.
        """
        # The PDF is the whole request, not a form, because forms write large files to the disk.
        data = await request.body()

        def work(emit: Callable[[UploadStep], None]):
            """Begin once the page is listening."""
            return read_upload(request, owner, data, emit)

        if request.headers.get("accept") == STEPS:
            return in_steps(work)
        return await work(lambda step: None)

    async def read_upload(
        request: Request, owner: str, data: bytes, emit: Callable[[UploadStep], None]
    ) -> DocumentInfo:
        """Read a PDF, get a long one ready to be searched, and keep its words."""

        def tell(doing: str, done: int, of: int) -> None:
            """Pass on how far it has come."""
            emit(UploadStep(doing=doing, done=done, of=of))

        try:
            found = await pdf_reader.read(data, request.app.state.scan_reader, tell)
        except Refused as problem:
            raise HTTPException(422, str(problem)) from problem
        pages, index = found.pages, None
        if engine := request.app.state.document_engine:  # without a key, no question is answered
            index = await engine.prepare(pages, lambda done, of: tell("search", done, of))
        if sessions.owner(request) != owner:  # signed out while it was being read
            raise HTTPException(401, "Please sign in first.")
        kept = documents.add(owner, pages, index)
        return DocumentInfo(
            id=kept.id,
            pages=len(pages.pages),
            sections=pages.sections,
            pictures=found.pictures,
            jumbled=found.jumbled,
            scans=[
                ScannedPage(page=p.pdf_page, lines=[line.text for line in p.scan])
                for p in pages.pages
                if p.from_image and p.scan
            ],
        )

    @app.post("/api/document/{key}/ask", dependencies=[ask_limit])
    async def ask_document(
        key: str,
        body: DocumentQuestion,
        owner: Annotated[str, Depends(uploader)],
        engine: Annotated[DocumentEngine, service("document_engine")],
    ) -> Answer:
        """Answer a question from one uploaded PDF, and from nothing else."""
        document = documents.get(owner, key)
        if document is None:
            raise HTTPException(410, GONE)
        return await engine.ask(
            document, body.question.strip(), body.history, body.passage, body.language
        )

    @app.delete("/api/document/{key}", status_code=204)
    async def forget_document(key: str, request: Request) -> None:
        """Forget a PDF, because its chat was deleted. Nothing happens if it is already gone."""
        documents.remove(sessions.owner(request), key)

    @app.post("/api/live", dependencies=[live_limit])
    async def live(body: LiveRequest, broker: Annotated[LiveBroker, service("broker")]) -> dict:
        """Start a voice and camera session."""
        return await broker.start(body.sdp, body.history, body.language, body.letter)

    @app.post("/api/live/end", status_code=204, dependencies=[ended_limit])
    async def live_end(body: EndRequest, broker: Annotated[LiveBroker, service("broker")]) -> None:
        """Close a call that was given up on while it was still connecting."""
        await broker.end(body.id)

    @app.post("/api/live/ended", status_code=204, dependencies=[ended_limit])
    async def live_ended(body: CallReport) -> None:
        """Record how a voice call went. The call itself never passes through this server."""
        tracing.record_call(
            model=settings.live_model,
            backend_model=settings.live_backend_model,
            seconds=body.seconds,
            camera_seconds=min(body.camera_seconds, body.seconds),
            ended_by=body.ended_by,
            tool_calls=body.tool_calls,
            usage=SimpleNamespace(
                input_tokens=body.input_tokens,
                output_tokens=body.output_tokens,
                total_tokens=body.input_tokens + body.output_tokens,
                input_tokens_details=SimpleNamespace(
                    cached_tokens=body.cached_tokens, cache_write_tokens=body.cache_write_tokens
                ),
                output_tokens_details=SimpleNamespace(reasoning_tokens=body.reasoning_tokens),
            ),
        )

    # Last, because it answers every path the routes above did not.
    if settings.frontend_dist.exists():
        app.mount("/", StaticFiles(directory=settings.frontend_dist, html=True), name="site")
    return app


app = create_app()
