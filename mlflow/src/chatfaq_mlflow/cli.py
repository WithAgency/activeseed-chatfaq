"""``chatfaq-mlflow``: migrate MLflow's database, then start the server.

All options come from :class:`~chatfaq_mlflow.settings.ServerSettings`, so
the container's command is just ``chatfaq-mlflow``.
"""

import logging
import os
import subprocess
import sys

from chatfaq_mlflow.settings import PREFIX, ServerSettings

logger = logging.getLogger(__name__)


def server_command(settings: ServerSettings) -> list[str]:
    """The ``mlflow server`` command line for these settings.

    Host and origin lists extend MLflow's defaults (localhost, private IPs)
    rather than replace them, since passing the option drops the defaults.
    """
    from mlflow.server.security_utils import get_default_allowed_hosts

    command = [
        sys.executable, "-m", "mlflow", "server",
        "--app-name", "chatfaq-auth",
        "--host", "0.0.0.0",
        "--port", str(settings.port),
        "--workers", str(settings.mlflow_workers),
        "--backend-store-uri", settings.sqlalchemy_url,
        "--static-prefix", PREFIX,
        "--artifacts-destination", settings.mlflow_artifacts_destination,
    ]
    if settings.allowed_hosts:
        hosts = [*get_default_allowed_hosts(), *settings.allowed_hosts]
        command += ["--allowed-hosts", ",".join(hosts)]
    if settings.allowed_origins:
        command += ["--cors-allowed-origins", ",".join(settings.allowed_origins)]
    return command


def main() -> None:
    """Create or upgrade MLflow's tables, then replace this process with the server."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    settings = ServerSettings()
    # Creates the tables on an empty database and upgrades them otherwise.
    subprocess.run(
        [sys.executable, "-m", "mlflow", "db", "upgrade", settings.sqlalchemy_url], check=True
    )
    command = server_command(settings)
    logger.info("Starting MLflow on port %s", settings.port)
    os.execv(command[0], command)
