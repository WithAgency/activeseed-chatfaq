# MLflow behind the ChatFAQ login (see src/chatfaq_mlflow).
FROM python:3.14-slim

# uv from PyPI: the build platform can't pull from ghcr.io.
RUN pip install --no-cache-dir uv==0.13.15

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    MLFLOW_DISABLE_AGENT_HINT=1

WORKDIR /app

# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH"
RUN useradd --create-home mlflow
USER mlflow

EXPOSE 5000
CMD ["chatfaq-mlflow"]
