"""Application settings, read from environment variables (and an optional .env file).

Every setting has a safe default so that a fresh clone with no configuration starts
in scripted demo mode with mock adapters.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from kaam_saathi.gemini.client import VertexTarget


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = Field(default="development", description="development, test or production")
    port: int = 8080
    log_level: str = "INFO"
    # json: one JSON object per line (Cloud Logging); text: plain lines for local work.
    log_format: str = "json"

    # Public-link caps on Gemini Live sessions (scripted sessions are not capped).
    live_max_concurrent: int = 5
    live_sessions_per_ip_hour: int = 15
    live_daily_minutes: float = 180.0

    # Live voice (Gemini Live API)
    gemini_live_model: str = "gemini-4-live"
    gemini_live_voice: str = "Kore"
    # Function behaviour for Live tool calls: BLOCKING, NON_BLOCKING or empty (model default).
    live_tool_behavior: str = "BLOCKING"
    # Optional BCP-47 speech language (empty: the model follows the speaker's language).
    live_language_code: str = ""
    session_max_seconds: int = 600
    session_idle_seconds: int = 90
    # Delay between streamed words of scripted replies (seconds).
    scripted_word_delay: float = 0.06

    # Database: SQLite file by default; PostgreSQL / Cloud SQL via DATABASE_URL.
    database_url: str = "sqlite:///./data/kaam_saathi.db"
    seed_demo: bool = True

    # Gemini
    gemini_api_key: str = Field(default="", repr=False)
    gemini_text_model: str = "gemini-4-hydrogen"
    gemini_embedding_model: str = "gemini-embedding-2"
    # Text-to-speech model, used only by the live evaluation (clean speech for the noise test).
    gemini_tts_model: str = "gemini-3.8-flash-tts"
    embedding_dim: int = 768
    # Gemini through Vertex AI instead of the API key (billed to the project's Cloud Billing
    # account, credentials from the service account). Empty: use GEMINI_API_KEY.
    gemini_vertex_project: str = ""
    gemini_vertex_location: str = "global"
    # Location for the Live API on Vertex AI. Empty: GEMINI_VERTEX_LOCATION.
    gemini_live_location: str = ""

    # CMMS: demo (database-backed mock) | rest (real system, see kaam_saathi/cmms/rest_cmms.py)
    cmms_adapter: str = "demo"
    cmms_base_url: str = ""
    cmms_api_token: str = Field(default="", repr=False)

    # Retrieval: lexical | hybrid | vertex. Empty = hybrid when a key is set, else lexical.
    retriever: str = ""
    # Vertex AI Search (K13): used when RETRIEVER=vertex and a data store is set. Credentials
    # come from Application Default Credentials (the Cloud Run service account).
    vertex_search_project: str = ""
    vertex_search_location: str = "global"
    vertex_search_data_store: str = ""
    vertex_search_engine: str = ""
    # Phone channel (K15): "" (off) or "twilio" (Twilio Media Streams). The auth token checks
    # Twilio's webhook signature and signs the stream; a call needs a Gemini key for speech.
    phone_provider: str = ""
    twilio_auth_token: str = Field(default="", repr=False)
    phone_public_url: str = ""  # e.g. https://kaam-saathi-xyz.a.run.app (default: request host)
    phone_default_language: str = "hi-en"
    # Minimum cosine similarity for a dense-only match to count as "relevant".
    dense_threshold: float = 0.6

    @property
    def gemini_key_set(self) -> bool:
        """Real Gemini is configured: an API key, or a Vertex AI project."""
        if self.gemini_vertex_project.strip():
            return True
        key = self.gemini_api_key.strip()
        return bool(key) and not key.lower().startswith(("placeholder", "your-", "changeme"))

    @property
    def gemini_vertex(self) -> VertexTarget | None:
        project = self.gemini_vertex_project.strip()
        return VertexTarget(project, self.gemini_vertex_location) if project else None

    @property
    def gemini_live_vertex(self) -> VertexTarget | None:
        v = self.gemini_vertex
        if v is None or not self.gemini_live_location:
            return v
        return VertexTarget(v.project, self.gemini_live_location)

    @property
    def retriever_name(self) -> str:
        if self.retriever == "vertex" and not self.vertex_configured:
            return "hybrid" if self.gemini_key_set else "lexical"  # not configured: fall back
        if self.retriever:
            return self.retriever
        return "hybrid" if self.gemini_key_set else "lexical"

    @property
    def vertex_configured(self) -> bool:
        return bool(self.vertex_search_project and self.vertex_search_data_store)

    @property
    def mode(self) -> str:
        """`live` when a Gemini key is configured, otherwise `scripted`."""
        return "live" if self.gemini_key_set else "scripted"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
