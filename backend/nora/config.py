"""Settings. Every tunable value lives here and can be overridden in `.env`."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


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
    vision_model: str = "gpt-6.2-sol"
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
    max_json_bytes: int = 256 * 1024

    # A code visitors must type before they can use Nora. Set one on any copy others can reach.
    access_code: SecretStr = SecretStr("")
    sign_ins_per_minute: int = 5  # for each visitor, so a code can't be guessed quickly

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
    frontend_dist: Path = ROOT / "frontend" / "dist"

    @property
    def has_key(self) -> bool:
        """Has the owner filled in an OpenAI key?"""
        return bool(self.openai_api_key.get_secret_value().strip())


@lru_cache
def get_settings() -> Settings:
    """Read `.env` once and reuse the result."""
    return Settings()
