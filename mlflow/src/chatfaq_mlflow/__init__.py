"""MLflow server plugin that puts the ChatFAQ login in front of MLflow.

Registered as the ``chatfaq-auth`` entry point of ``mlflow.app``, so it is
started with ``mlflow server --app-name chatfaq-auth`` (the ``chatfaq-mlflow``
launcher does that). This is MLflow's documented hook for custom
authentication: https://mlflow.org/docs/latest/self-hosting/security/custom/
"""

from fastapi import FastAPI
from flask import Flask


def create_app(app: Flask | None = None) -> FastAPI:
    """Build MLflow's app with the ChatFAQ login on every route.

    MLflow calls this as a uvicorn factory, without arguments, in each worker.
    Like MLflow's own ``basic-auth`` app it wraps the Flask app in MLflow's
    FastAPI app, so the native FastAPI routes (OTLP ingest, artifacts...) are
    covered too. Only uvicorn, MLflow's default server, is supported.

    Parameters
    ----------
    app
        MLflow's Flask app; defaults to ``mlflow.server.app``.
    """
    # Imported here: importing mlflow.server sets up the tracking server, which
    # must only happen in the server's workers, not when MLflow lists plugins.
    from mlflow.server import app as mlflow_app
    from mlflow.server.fastapi_app import create_fastapi_app

    from chatfaq_mlflow import auth
    from chatfaq_mlflow.settings import AuthSettings

    fastapi_app = create_fastapi_app(app or mlflow_app)
    auth.install(fastapi_app, AuthSettings())
    return fastapi_app
