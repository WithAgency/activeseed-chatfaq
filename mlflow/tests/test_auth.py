"""The ChatFAQ login check, against a stand-in app and a fake backend."""

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from chatfaq_mlflow import auth
from chatfaq_mlflow.settings import AuthSettings, ServerSettings

AUTH_URL = "http://back.internal/back/api/people/people/"
GATE_TOKEN = "gate-secret"
VALID_TOKEN = "fsm-token"
VALID_SESSION = "django-session"


class FakeBackend:
    """``/back/api/people/people/``: logged in for the valid token or session only."""

    def __init__(self, *, down: bool = False):
        self.calls = 0
        self.down = down

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        if self.down:
            raise httpx.ConnectError("backend down")
        logged_in = request.headers.get("authorization") == f"Token {VALID_TOKEN}" or (
            request.headers.get("cookie") == f"sessionid={VALID_SESSION}"
        )
        return httpx.Response(200, json={"is_authenticated": logged_in})


def make_client(backend: FakeBackend, **settings) -> httpx.AsyncClient:
    """An HTTP client on a stand-in for MLflow that answers ``ok`` everywhere."""
    app = FastAPI()

    @app.api_route("/mlflow/{path:path}", methods=["GET", "POST"])
    async def mlflow(path: str):
        return "ok"

    auth.install(
        app,
        AuthSettings(
            chatfaq_auth_url=AUTH_URL,
            mlflow_gate_token=SecretStr(GATE_TOKEN),
            **settings,
        ),
        httpx.AsyncClient(transport=httpx.MockTransport(backend)),
    )
    return httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="https://chatfaq.test")


@pytest.fixture
def backend():
    return FakeBackend()


async def test_no_login_is_rejected(backend):
    async with make_client(backend) as client:
        response = await client.post("/mlflow/api/2.0/mlflow/experiments/search")
    assert response.status_code == 401
    assert backend.calls == 0


async def test_browser_without_login_goes_to_login_page(backend):
    async with make_client(backend) as client:
        response = await client.get("/mlflow/", headers={"Accept": "text/html"})
    assert response.status_code == 307
    assert response.headers["location"] == "/login"


@pytest.mark.parametrize("path", ["/mlflow/health", "/mlflow/version"])
async def test_probes_are_public(backend, path):
    async with make_client(backend) as client:
        response = await client.get(path)
    assert response.status_code == 200


async def test_gate_token_skips_the_backend(backend):
    async with make_client(backend) as client:
        response = await client.post(
            "/mlflow/v1/traces", headers={"Authorization": f"Bearer {GATE_TOKEN}"}
        )
    assert response.status_code == 200
    assert backend.calls == 0


@pytest.mark.parametrize("scheme", ["Bearer", "Token"])
async def test_chatfaq_token_header_is_accepted(backend, scheme):
    async with make_client(backend) as client:
        response = await client.get(
            "/mlflow/ajax-api/x", headers={"Authorization": f"{scheme} {VALID_TOKEN}"}
        )
    assert response.status_code == 200


async def test_wrong_token_header_is_rejected(backend):
    async with make_client(backend) as client:
        response = await client.get("/mlflow/x", headers={"Authorization": "Bearer nope"})
    assert response.status_code == 401


async def test_admin_token_cookie_is_accepted(backend):
    # The admin stores the token JSON-encoded, then URL-encoded.
    async with make_client(backend) as client:
        client.cookies.set("token", f"%22{VALID_TOKEN}%22")
        response = await client.get("/mlflow/x")
    assert response.status_code == 200


async def test_django_session_is_accepted(backend):
    async with make_client(backend) as client:
        client.cookies.set("sessionid", VALID_SESSION)
        response = await client.get("/mlflow/x")
    assert response.status_code == 200


async def test_stale_token_cookie_falls_back_to_session(backend):
    async with make_client(backend) as client:
        client.cookies.set("token", "stale")
        client.cookies.set("sessionid", VALID_SESSION)
        response = await client.get("/mlflow/x")
    assert response.status_code == 200


async def test_accepted_login_is_cached(backend):
    headers = {"Authorization": f"Token {VALID_TOKEN}"}
    async with make_client(backend) as client:
        for _ in range(3):
            assert (await client.get("/mlflow/x", headers=headers)).status_code == 200
    assert backend.calls == 1


async def test_cache_can_be_turned_off(backend):
    headers = {"Authorization": f"Token {VALID_TOKEN}"}
    async with make_client(backend, mlflow_auth_cache_seconds=0) as client:
        for _ in range(2):
            await client.get("/mlflow/x", headers=headers)
    assert backend.calls == 2


async def test_backend_down_fails_closed():
    async with make_client(FakeBackend(down=True)) as client:
        response = await client.get(
            "/mlflow/x", headers={"Authorization": f"Token {VALID_TOKEN}"}
        )
    assert response.status_code == 401


def test_server_settings_from_environment(monkeypatch):
    monkeypatch.setenv("CHATFAQ_AUTH_URL", AUTH_URL)
    monkeypatch.setenv("MLFLOW_DATABASE_URL", "postgres://u:p@db:5432/mlflow")
    monkeypatch.setenv("MLFLOW_PUBLIC_URL", "https://chatfaq.example/")
    monkeypatch.setenv("MLFLOW_ALLOWED_HOSTS", "http://mlflow.internal:5000, other")
    settings = ServerSettings()
    assert settings.sqlalchemy_url == "postgresql+psycopg://u:p@db:5432/mlflow"
    assert settings.allowed_hosts == ["mlflow.internal:5000", "other", "chatfaq.example"]
    assert settings.allowed_origins == ["https://chatfaq.example"]
    assert settings.mlflow_gate_token is None
