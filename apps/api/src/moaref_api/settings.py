from functools import lru_cache
from typing import Literal, Self

from pydantic import AnyHttpUrl, Field, PostgresDsn, RedisDsn, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from moaref_api.domain.money import LIMITS
from moaref_api.secrets import in_production, weak_database, weak_secret


class Settings(BaseSettings):
    """Every setting is an env var with the ``MOAREF_`` prefix.

    The README "Configuration" table is generated from this class (``scripts/config_table.py``).
    """

    model_config = SettingsConfigDict(
        env_prefix="MOAREF_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    env: Literal["dev", "test", "staging", "prod"] = "dev"  # stricter checks in staging and prod
    root_path: str = "/api"  # HTTPRoute rewrites /api → /
    public_url: AnyHttpUrl = AnyHttpUrl("https://moaref.resana.ai")  # links in messages and events
    database_url: PostgresDsn  # postgresql+asyncpg://…
    # of one process: (pool + overflow) x processes stays below the database's max_connections
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=5, ge=0, le=100)
    redis_url: RedisDsn | None = None  # Valkey; idempotency keys, caches, short-lived state
    kafka_bootstrap: str | None = None  # None disables the outbox relay and consumers (local runs)
    oidc_issuer: AnyHttpUrl  # Resana identity ("Sign in with Resana")
    oidc_jwks_url: AnyHttpUrl  # signing keys of the identity provider
    oidc_audience: str = "moaref"  # expected `aud` of access tokens
    # Core Platform API
    platform_api_url: AnyHttpUrl = AnyHttpUrl("https://core.resana.ai/platform/v1")
    platform_token_url: AnyHttpUrl | None = None  # client-credentials token endpoint of identity
    platform_client_id: str = "moaref-api"  # service client of this product (deploy/resana)
    platform_client_secret: SecretStr = SecretStr("")  # from Vault
    # the shared Core's organisation members join the referral program on first use, no invite
    org_members_join: bool = False
    gateway_base_url: AnyHttpUrl | None = None  # where Core's product gateway reaches this API
    platform_timeout_seconds: float = 5.0  # per call to Core
    secret_key: SecretStr  # HMAC contact keys and field encryption (Vault in staging/prod)
    # least and most toman of one reward an assistant may set; a person only gets a warning
    reward_limits_toman: tuple[int, int] = LIMITS["reward"]
    otel_endpoint: str | None = None  # OTLP/HTTP, e.g. http://otel-collector:4318
    log_level: str = "INFO"  # DEBUG, INFO, WARNING, ERROR
    cors_origins: list[str] = []  # browsers call the API through the web BFF, so usually empty
    # Host headers the MCP endpoint accepts (DNS-rebinding protection)
    mcp_allowed_hosts: list[str] = [
        "moaref.resana.ai",
        "moaref-api.moaref.svc",
        "moaref-api.moaref.svc:8000",
        "localhost",
        "localhost:8000",
        "api:8000",
        "test",
    ]
    mcp_url: AnyHttpUrl | None = None  # public URL of /mcp (RFC 9728); unset: the request's own
    appeal_review_days: int = Field(default=7, ge=1, le=30)  # target in Tehran calendar days
    authz_cache_seconds: int = 60  # cache of Core authorisation answers
    # short links, cards and QR codes are served by moaref-share under this origin (/r, /c, /q)
    share_url: AnyHttpUrl | None = None
    web_url: AnyHttpUrl | None = None  # moaref-web origin for links in messages; default public_url
    # shared secret of moaref-share's internal calls (link lookup, click batches); Vault in prod
    internal_token: SecretStr = SecretStr("")
    clickhouse_url: str | None = None  # click analytics at scale; Postgres link_events otherwise
    # false: no per-user, org or IP rate limits (CI's contract fuzzing); refused in staging and prod
    rate_limits: bool = True
    # Core holds the models, the keys and each organisation's AI budget (ADR 0015)
    # share-message and announcement drafts from Core's AI layer; false: ready-made texts only
    ai_enabled: bool = True
    # cross-product connections (all optional): which partner events and hand-offs are honoured
    connect_kadr: bool = True  # kadr.job.*, kadr.application.*, kadr.candidate.hired
    connect_fori: bool = True  # fori.application.*, fori.candidate.hired
    # Fori's API (its manifest's api_url), called with a token Core issues for audience fori
    # a Fori hire's first working day (fori.hires:read); unset: the day of the hire
    fori_api_url: AnyHttpUrl | None = None
    connect_pazira: bool = True  # pazira.probation.ended, pazira.new_hire.withdrawn
    connect_ahanroba: bool = True  # pool hand-off fields in moaref.referral.status_changed
    # browser companion (old Core only): refer_candidate takes a person found on the web (ADR 0020)
    companion_tools: bool = False

    @model_validator(mode="after")
    def _production_guards(self) -> Self:
        if in_production(self.env):
            if self.redis_url is None or self.kafka_bootstrap is None:
                raise ValueError("redis_url and kafka_bootstrap are required in staging and prod")
            if weak_database(str(self.database_url)):
                raise ValueError("database_url has a development password")
            if weak_secret(self.secret_key.get_secret_value(), 32):
                raise ValueError("secret_key must be a real secret of at least 32 characters")
            if weak_secret(self.internal_token.get_secret_value(), 32):
                raise ValueError("internal_token must be a real secret of at least 32 characters")
            if not self.rate_limits:
                raise ValueError("rate_limits cannot be switched off in staging and prod")
            if not self.platform_token_url or not self.platform_client_id.strip():
                raise ValueError("platform_token_url and platform_client_id are required")
            if weak_secret(self.platform_client_secret.get_secret_value()):
                raise ValueError("platform_client_secret is missing, short or a development value")
            if not any(host.strip() for host in self.mcp_allowed_hosts):
                raise ValueError("mcp_allowed_hosts must include the Core gateway target")
        return self

    @property
    def secret_bytes(self) -> bytes:
        return self.secret_key.get_secret_value().encode()

    @property
    def share_origin(self) -> str:
        return str(self.share_url or self.public_url).rstrip("/")

    @property
    def web_origin(self) -> str:
        return str(self.web_url or self.public_url).rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
