"""Settings. Every tunable value lives here and can be overridden in `.env`."""

from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]

# Short ones are fine on your own computer. On a hosted copy strangers can try to guess.
MIN_PASSWORD, MIN_HOSTED_PASSWORD = 4, 12


class Settings(BaseSettings):
    """Defaults for every setting. Names in `.env` start with NORA_, except the OpenAI ones."""

    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", env_prefix="NORA_", extra="ignore", populate_by_name=True
    )

    openai_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="OPENAI_API_KEY")
    # Keys from a project with US data residency need https://us.api.openai.com/v1
    openai_base_url: str = Field(
        default="https://api.openai.com/v1", validation_alias="OPENAI_BASE_URL"
    )

    # Models. "low" effort keeps replies quick; the quote check catches weak answers.
    answer_model: str = "gpt-6.2-sol"
    reasoning_effort: str = "low"
    max_output_tokens: int = 4000
    # Compares each sentence of an answer with its quotes. Small, because it runs on every answer.
    support_check: bool = True
    support_model: str = "gpt-6-luna"
    # Start that check as soon as the answer is written, while the rest of the reply still arrives.
    early_check: bool = True
    # For each of its two tries. After that, a risky answer gives way to its quotes.
    support_timeout_s: float = 6.0
    # OpenAI's Fast mode for answers and that check. Twice the price, and it saved only about
    # 0.3 seconds an answer when measured (docs/operations.md), so it is off.
    fast_mode: bool = False
    # Have OpenAI load the handbook when someone signs in, so the first answer needn't wait for it.
    load_early: bool = True
    vision_model: str = "gpt-6.2-sol"
    search_model: str = "text-embedding-3-small"  # finds the right pages of a very long PDF
    live_model: str = "gpt-live-1.2"
    live_backend_model: str = "gpt-6-luna"
    live_voice: str = "marin"
    # Reviews failed accuracy checks (evals/). Not the model that answers, so it isn't marking
    # its own work.
    judge_model: str = "gpt-6.2-astra"
    openai_timeout_s: float = 30.0  # for a whole call, any second try included

    # Limits that protect the key owner's bill.
    daily_budget_usd: float = 5.0  # for everyone together; 0 means no limit
    live_max_seconds: int = 300
    asks_per_minute: int = 20
    letters_per_minute: int = 6
    live_starts_per_hour: int = 12
    max_image_bytes: int = 8 * 1024 * 1024
    # A letter that is a PDF. All its pages are looked at together, at about a cent each.
    max_letter_pdf_bytes: int = 20 * 1024 * 1024
    max_letter_pages: int = 12
    max_json_bytes: int = 256 * 1024

    # Questions about a PDF someone uploads.
    # Off on a hosted copy unless this says otherwise, because the files come from strangers.
    uploads: bool | None = None
    max_pdf_bytes: int = 50 * 1024 * 1024
    max_pdf_pages: int = 500
    max_pdf_characters: int = 2_000_000
    # A PDF up to this size is read whole for every question. That is about 100,000 tokens of
    # English, and keeps a first question near 25 cents. Other languages count for more.
    whole_pdf_characters: int = 430_000
    # Of a longer one, only the likeliest pages are read. If they don't answer, more are.
    first_look_characters: int = 60_000
    second_look_characters: int = 300_000
    # Pages that are pictures or jumbled. Each costs 1 to 3 cents to read, once, at the upload.
    max_scanned_pages: int = 20
    scan_timeout_s: float = 60.0  # for each scanned page. A full page of numbers takes about 30
    pdf_seconds: float = 20.0  # one page takes longer than this only in a very odd or harmful file
    pdf_all_seconds: float = 120.0  # for all pages together
    pdf_idle_s: int = 60 * 60  # the text is forgotten after this long without a question
    uploads_per_hour: int = 10
    uploads_budget_share: float = Field(default=0.5, ge=0, le=1)  # of daily_budget_usd

    # A code visitors must type before they can use Nora. Set one on any copy others can reach.
    access_code: SecretStr = SecretStr("")
    sign_ins_per_minute: int = 5  # for each visitor, so a password can't be guessed quickly
    # The demo/demo account that setup creates. Everyone knows its password.
    demo_account: bool = True
    # Can others reach this copy? The Docker image says yes. A web address in allowed_origins that
    # isn't this computer's own means yes too. A hosted copy has stricter rules for signing in.
    hosted: bool = False

    # Offer to check a few official websites when the handbook has no answer.
    web_search: bool = True
    web_searches_per_hour: int = 10

    # Jobs that take several steps, such as an appeal. A paused one waits this long for an answer.
    jobs_per_hour: int = 30
    job_waits_s: int = 15 * 60

    # Web addresses that may call the API: the development server, then Nora herself.
    allowed_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]
    # Tracing, for the Arize Phoenix dashboard. See docs/observability.md.
    tracing: bool = False
    # Also record questions, answers and what letters say. Only for made-up test data.
    trace_content: bool = False
    trace_url: str = "http://127.0.0.1:6006/v1/traces"
    timezone: str = "America/Chicago"
    log_level: str = "INFO"

    # Files.
    handbook_pdf: Path = ROOT / "data" / "handbook.pdf"
    handbook_json: Path = ROOT / "data" / "handbook.json"
    chart_transcripts: Path = ROOT / "data" / "chart_transcripts.json"
    users_file: Path = ROOT / "data" / "users.json"
    frontend_dist: Path = ROOT / "frontend" / "dist"

    @property
    def is_hosted(self) -> bool:
        """Can others reach this copy, as far as the settings tell?"""
        names = {urlsplit(origin).hostname for origin in self.allowed_origins}
        return self.hosted or bool(names - {"localhost", "127.0.0.1", "::1"})

    @property
    def uploads_on(self) -> bool:
        """May people upload PDFs here? Unless the owner chose, only on a copy of their own."""
        return not self.is_hosted if self.uploads is None else self.uploads

    @property
    def min_password(self) -> int:
        """The shortest password that works on this copy."""
        return MIN_HOSTED_PASSWORD if self.is_hosted else MIN_PASSWORD

    @property
    def has_key(self) -> bool:
        """Has the owner filled in an OpenAI key?"""
        return bool(self.openai_api_key.get_secret_value().strip())


@lru_cache
def get_settings() -> Settings:
    """Read `.env` once and reuse the result."""
    return Settings()
