"""Configuration of the MLflow component, read once from the environment.

Two classes, because two processes read them: the uvicorn workers only need
what the login check uses (:class:`AuthSettings`), while the ``chatfaq-mlflow``
launcher also needs the database and server options (:class:`ServerSettings`).
"""

from typing import Annotated
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

#: Where MLflow is mounted, both behind the ingress and in ``--static-prefix``.
PREFIX = "/mlflow"


class AuthSettings(BaseSettings):
    """What the login check needs, in every uvicorn worker."""

    model_config = SettingsConfigDict(frozen=True)

    chatfaq_auth_url: str = Field(
        description="Backend endpoint that tells whether a token or session is logged in "
        "(``<back private URL>/back/api/people/people/``).",
    )
    mlflow_gate_token: SecretStr | None = Field(
        default=None,
        description="Shared secret for the ChatFAQ backend, which has no ChatFAQ token of its own.",
    )
    chatfaq_login_url: str = Field(
        default="/login",
        description="Where browsers without a login are sent.",
    )
    mlflow_auth_cache_seconds: float = Field(
        default=60,
        ge=0,
        description="How long an accepted login is trusted before asking the backend again.",
    )


class ServerSettings(AuthSettings):
    """Everything the ``chatfaq-mlflow`` launcher needs to start the server."""

    mlflow_database_url: str = Field(
        description="PostgreSQL URL of MLflow's own database; ``postgres://`` is accepted.",
    )
    mlflow_public_url: str | None = Field(
        default=None,
        description="Public origin of the app (``https://<domain>``). Browsers send it as "
        "``Origin`` and ``Host``, so MLflow's host and CORS checks must allow it.",
    )
    mlflow_allowed_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description="Extra ``Host`` values to accept, comma-separated (e.g. the private host "
        "the backend calls). Localhost and private IPs are always accepted.",
    )
    port: int = 5000
    mlflow_workers: int = 2
    mlflow_artifacts_destination: str = Field(
        # Traces and datasets live in PostgreSQL; nothing that matters is
        # stored as an artifact, so the container's disk is fine.
        default="/tmp/mlflow-artifacts",
    )

    @field_validator("mlflow_allowed_hosts", mode="before")
    @classmethod
    def _split_hosts(cls, value):
        """Accept a comma-separated list of hosts or URLs (as the platform gives them)."""
        if isinstance(value, str):
            value = [item.strip() for item in value.split(",") if item.strip()]
        return [urlsplit(item).netloc if "://" in item else item for item in value]

    @property
    def sqlalchemy_url(self) -> str:
        """The database URL with an explicit driver, as SQLAlchemy needs it.

        The platform hands out ``postgres://`` URLs, which SQLAlchemy rejects.
        """
        url = self.mlflow_database_url
        for scheme in ("postgres://", "postgresql://"):
            if url.startswith(scheme):
                return "postgresql+psycopg://" + url[len(scheme) :]
        return url

    @property
    def allowed_hosts(self) -> list[str]:
        """``Host`` headers to accept besides MLflow's localhost/private-IP defaults."""
        hosts = list(self.mlflow_allowed_hosts)
        if self.mlflow_public_url:
            hosts.append(urlsplit(self.mlflow_public_url).netloc)
        return hosts

    @property
    def allowed_origins(self) -> list[str]:
        """Origins allowed to write: the app itself, so the MLflow UI can save things."""
        return [self.mlflow_public_url.rstrip("/")] if self.mlflow_public_url else []
