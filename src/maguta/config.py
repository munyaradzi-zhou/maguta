"""Runtime settings, loaded from environment variables (prefix ``MAGUTA_``) or a local ``.env``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration in one validated object. Secrets never have defaults."""

    model_config = SettingsConfigDict(
        env_prefix="MAGUTA_", env_file=".env", extra="ignore", populate_by_name=True
    )

    data_dir: Path = Path("data")
    environment: str = "local"  # "local" or "azure"; tags traces
    country: str = "ZWE"  # ISO alpha 3 of the country to build (maguta.country)
    http_timeout_s: float = 60.0
    http_user_agent: str | None = None
    # Verify TLS against the operating system trust store instead of certifi. Needed behind
    # corporate proxies or antivirus HTTPS inspection, whose root CA only the OS trusts.
    use_system_trust_store: bool = False

    hdx_base_url: str = "https://data.humdata.org"
    fewsnet_base_url: str = "https://fdw.fews.net/api"
    worldbank_base_url: str = "https://api.worldbank.org/v2"
    faostat_catalogue_url: str = "https://bulks-faostat.fao.org/production/datasets_E.json"

    # Optional FEWS NET Data Warehouse login (HTTP Basic). Public data needs none; a login
    # can reveal data shared only with registered users.
    fewsnet_username: str | None = None
    fewsnet_password: SecretStr | None = None
    hapi_app_identifier: SecretStr | None = None
    reliefweb_appname: str | None = None
    ipc_api_key: SecretStr | None = None

    # Knowledge graph (Neo4j 5). Local: `docker compose up -d neo4j`.
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr | None = None
    neo4j_database: str | None = None

    # Chat model for the agent: an Azure OpenAI deployment in Azure AI Foundry (v1 API).
    azure_openai_endpoint: str | None = None
    azure_openai_api_key: SecretStr | None = None
    azure_openai_use_identity: bool = False  # Entra ID (managed identity in Azure) instead of a key
    azure_openai_chat_deployment: str | None = None
    azure_openai_embedding_deployment: str | None = None
    # Embeddings on another resource than the chat model (default: the chat endpoint and auth)
    azure_openai_embedding_endpoint: str | None = None
    azure_openai_embedding_api_key: SecretStr | None = None
    embedding_dimensions: int = 1024  # text-embedding-3 vectors shortened server side

    # Report passage index. Local: `docker compose up -d qdrant`.
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr | None = None

    # Tracing (Langfuse). Read with or without the MAGUTA_ prefix, as the Langfuse docs name them.
    langfuse_public_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("MAGUTA_LANGFUSE_PUBLIC_KEY", "LANGFUSE_PUBLIC_KEY"),
    )
    langfuse_secret_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("MAGUTA_LANGFUSE_SECRET_KEY", "LANGFUSE_SECRET_KEY"),
    )
    langfuse_host: str | None = Field(
        default=None,
        validation_alias=AliasChoices("MAGUTA_LANGFUSE_HOST", "LANGFUSE_HOST", "LANGFUSE_BASE_URL"),
    )

    # Public web service (`maguta serve`): limits that keep the demo's model spend bounded.
    api_questions_per_minute: int = 4  # per client address
    api_questions_per_day: int = 300  # whole service, reset at midnight UTC
    api_question_max_chars: int = 300
    brief_dir: Path | None = None  # the brief to serve; default: newest under data/briefs


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process wide settings singleton."""
    return Settings()
