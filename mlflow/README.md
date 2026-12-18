# MLflow

Traces, user feedback and evaluation datasets for the ActiveSeed chatbot,
served at `https://<chatfaq domain>/mlflow/`.

- **Who writes to it:** the ActiveSeed FSM (`activeseed-fsm`) sends one trace
  per conversation turn, when `ACTIVESEED_TRACING=on` for its environment.
  The backend attaches widget feedback to the conversation's latest turn
  (`back/apps/broker/feedback_tracing.py`).
- **Storage:** MLflow's own database (`mlflow`) in the app's PostgreSQL
  cluster. Traces and datasets are stored there; the container keeps nothing
  that matters.
- **Login:** MLflow's login doesn't match ours, so this package plugs into
  MLflow's [custom authentication hook](https://mlflow.org/docs/latest/self-hosting/security/custom/)
  (`mlflow server --app-name chatfaq-auth`). Every request needs a ChatFAQ
  login, checked against the backend's `/back/api/people/people/`:
  - people: the admin's `token` cookie, or Django's `sessionid`;
  - the FSM: its ChatFAQ token, as `MLFLOW_TRACKING_TOKEN`;
  - the backend: `MLFLOW_GATE_TOKEN`, a shared secret.

  Browsers without a login are sent to `/login`. Cross-site writes are
  blocked by MLflow's own security middleware.

## Layout

| Path | Role |
|---|---|
| `src/chatfaq_mlflow/__init__.py` | `create_app`, the `chatfaq-auth` MLflow app |
| `src/chatfaq_mlflow/auth.py` | The login check middleware |
| `src/chatfaq_mlflow/settings.py` | Configuration (pydantic-settings) |
| `src/chatfaq_mlflow/cli.py` | `chatfaq-mlflow`: migrate the DB, start `mlflow server` |

## Configuration

| Variable | Set to |
|---|---|
| `MLFLOW_DATABASE_URL` | MLflow's PostgreSQL database (`postgres://` is fine) |
| `CHATFAQ_AUTH_URL` | `<backend internal URL>/back/api/people/people/` |
| `MLFLOW_GATE_TOKEN` | Secret shared with the backend's `MLFLOW_TRACKING_TOKEN` |
| `MLFLOW_PUBLIC_URL` | `https://<chatfaq domain>`, allowed as `Host` and write `Origin` |
| `MLFLOW_ALLOWED_HOSTS` | Extra `Host` values or URLs, comma-separated (the private URL) |
| `CHATFAQ_LOGIN_URL` | Optional, default `/login` |
| `MLFLOW_AUTH_CACHE_SECONDS` | Optional, default `60` |
| `PORT`, `MLFLOW_WORKERS` | Optional, default `5000` and `2` |

`MLFLOW_GATE_TOKEN` must be created as a secret in Kerfufoo for every
environment (any long random string).

## Local run

```bash
uv sync
MLFLOW_DATABASE_URL=sqlite:///mlflow.db \
CHATFAQ_AUTH_URL=http://localhost:8000/back/api/people/people/ \
MLFLOW_GATE_TOKEN=dev uv run chatfaq-mlflow
```

## Tests

```bash
uv run pytest
```
