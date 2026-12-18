from functools import lru_cache
from typing import Literal, Self

from pydantic import AnyHttpUrl, RedisDsn, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every setting is an env var with the ``MOAREF_SHARE_`` prefix."""

    model_config = SettingsConfigDict(
        env_prefix="MOAREF_SHARE_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    env: Literal["dev", "test", "staging", "prod"] = "dev"
    # moaref-api inside the cluster: link lookups and click batches (never through the ingress)
    api_url: AnyHttpUrl = AnyHttpUrl("http://moaref-api.moaref.svc:8000")
    internal_token: SecretStr = SecretStr("")  # same value as MOAREF_INTERNAL_TOKEN of the API
    web_url: AnyHttpUrl = AnyHttpUrl("https://moaref.resana.ai")  # where /apply/{code} is served
    share_url: AnyHttpUrl | None = None  # public origin of this service; default web_url
    secret_key: SecretStr = SecretStr("dev-only-share-secret-change-me")  # daily visitor hashes
    redis_url: RedisDsn | None = None  # click buffer and rate limits shared by all pods
    lookup_cache_seconds: int = 60  # a revoked link stops redirecting within this time
    click_flush_seconds: float = 10.0  # clicks are sent in batches …
    click_batch: int = 1000  # … of at most this many events
    redirects_per_minute: int = 60  # per IP hash and link
    log_level: str = "INFO"

    @model_validator(mode="after")
    def _production_guards(self) -> Self:
        if self.env in {"staging", "prod"}:
            if self.redis_url is None:
                raise ValueError("redis_url is required in staging and prod (shared click buffer)")
            secret = self.secret_key.get_secret_value()
            if len(secret) < 32 or secret.startswith("dev-only"):
                raise ValueError("secret_key must be a real secret of at least 32 characters")
            if len(self.internal_token.get_secret_value()) < 32:
                raise ValueError("internal_token must be at least 32 characters")
        return self

    @property
    def web_origin(self) -> str:
        return str(self.web_url).rstrip("/")

    @property
    def share_origin(self) -> str:
        return str(self.share_url or self.web_url).rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()
