"""Require a ChatFAQ login on every MLflow request.

MLflow has no login that matches ours, so this middleware asks the ChatFAQ
backend instead. It accepts:

* people: the ChatFAQ admin's ``token`` cookie, or Django's ``sessionid``
  cookie (``/back/admin/``);
* programs: an ``Authorization: Bearer|Token`` header carrying either a ChatFAQ
  token (the FSM's) or ``MLFLOW_GATE_TOKEN`` (the backend, which has no
  ChatFAQ token of its own).

Tokens and sessions are checked against ``/back/api/people/people/`` and accepted
ones are cached for a short while. Cross-site writes riding on the cookie are
blocked by MLflow's own security middleware (``--cors-allowed-origins``).
"""

import hashlib
import hmac
import logging
import time
from urllib.parse import unquote

import httpx
from starlette.requests import Request
from starlette.responses import PlainTextResponse, RedirectResponse, Response

from chatfaq_mlflow.settings import PREFIX, AuthSettings

logger = logging.getLogger(__name__)

#: Reachable without login: the platform's health check and MLflow's version probe.
PUBLIC_PATHS = frozenset({f"{PREFIX}/health", f"{PREFIX}/version"})
#: Bound on the cache so a flood of distinct tokens cannot grow it forever.
MAX_CACHED_LOGINS = 10_000


class ChatFAQLogin:
    """Decides whether a request carries a valid ChatFAQ login.

    Parameters
    ----------
    settings
        Where to check logins, the backend's shared secret and the cache TTL.
    client
        HTTP client used to reach the backend. It lives as long as the worker.
    """

    def __init__(self, settings: AuthSettings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client
        # sha256(kind:credential) -> monotonic expiry. Hashed so a heap dump
        # does not hand out live tokens.
        self._accepted: dict[str, float] = {}

    async def is_logged_in(self, request: Request) -> bool:
        """Header tokens for programs, the admin's login cookies for people."""
        scheme, _, header_token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() in ("bearer", "token") and header_token:
            if self._is_gate_token(header_token):
                return True
            return await self._backend_accepts(token=header_token)

        # The admin stores its knox token JSON-encoded, hence the quotes.
        cookie_token = unquote(request.cookies.get("token", "")).strip('"')
        if cookie_token and await self._backend_accepts(token=cookie_token):
            return True
        session = request.cookies.get("sessionid", "")
        return bool(session) and await self._backend_accepts(session=session)

    def _is_gate_token(self, token: str) -> bool:
        """Constant-time comparison with the backend's shared secret, if one is set."""
        secret = self.settings.mlflow_gate_token
        return secret is not None and hmac.compare_digest(
            token.encode(), secret.get_secret_value().encode()
        )

    async def _backend_accepts(self, *, token: str = "", session: str = "") -> bool:
        """Ask the backend whether this knox token or Django session is a logged-in user."""
        key = hashlib.sha256(f"{'token' if token else 'session'}:{token or session}".encode())
        key = key.hexdigest()
        now = time.monotonic()
        if self._accepted.get(key, 0) > now:
            return True

        headers = {"Authorization": f"Token {token}"} if token else {"Cookie": f"sessionid={session}"}
        try:
            response = await self.client.get(self.settings.chatfaq_auth_url, headers=headers)
            accepted = response.status_code == 200 and response.json().get("is_authenticated") is True
        except (httpx.HTTPError, ValueError, AttributeError):
            # Fail closed; the exception text could carry the internal URL.
            logger.warning("Could not check a ChatFAQ login with the backend")
            return False

        if accepted:
            if len(self._accepted) >= MAX_CACHED_LOGINS:
                self._accepted.clear()
            self._accepted[key] = now + self.settings.mlflow_auth_cache_seconds
        return accepted


def install(app, settings: AuthSettings, client: httpx.AsyncClient | None = None) -> None:
    """Add the login check in front of every route of ``app``.

    It is the outermost middleware, so it covers both the Flask app MLflow
    mounts at ``/`` and the routes FastAPI serves natively (OTLP trace ingest,
    artifacts, gateway...), which never go through Flask's ``before_request``.

    Parameters
    ----------
    app
        MLflow's FastAPI application.
    settings
        Login configuration.
    client
        Injected in tests; by default one client per worker, never closed
        since it lives as long as the process.
    """
    login = ChatFAQLogin(settings, client or httpx.AsyncClient(timeout=httpx.Timeout(5)))

    @app.middleware("http")
    async def require_chatfaq_login(request: Request, call_next) -> Response:
        if request.url.path in PUBLIC_PATHS or await login.is_logged_in(request):
            return await call_next(request)
        if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
            return RedirectResponse(settings.chatfaq_login_url)
        return PlainTextResponse("Unauthorized", status_code=401)
