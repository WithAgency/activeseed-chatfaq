# Agent guidance

## Testing

- Backend: build `docker build -f back/Dockerfile -t chatfaq-back:modelw-2026.10-check .` (~77s; timeout 300s), then run `/code/.venv/bin/python manage.py test --verbosity 0` in that image with disposable local test environment variables (~7s; timeout 120s). The system `python` lacks Django.
- `chat_rag`: `cd chat_rag && PYENV_VERSION=3.14.2 poetry run python -m unittest discover -s tests -p 'test_*.py' -q` (~4s; timeout 60s).
- SDK static: `cd sdk && poetry check --lock && poetry run black --check --quiet . && poetry run isort --check-only --quiet chatfaq_sdk examples` (timeout 120s).
- SDK tests: `cd sdk && poetry run python -m unittest discover -s tests -p 'test_*.py' -q` (~1s; 6 tests; timeout 60s).
- SDK package: `cd sdk && poetry build` (~1s; timeout 120s); validate the wheel from an isolated Python 3.14 environment.
- Admin: run `pnpm run build` from `admin/` with disposable local Nuxt URLs (~30s; timeout 300s).
- Widget static: `cd widget && pnpm exec nuxt prepare && pnpm exec vue-tsc --noEmit --pretty false` (~9s; timeout 180s).
- Widget package: `cd widget && pnpm run package` (~9s; timeout 300s), then validate package entry points and `npm pack --dry-run --json`.
- Widget app build: `cd widget && pnpm run build` (~14s; timeout 300s).
- Always redirect output to a temporary file; stay quiet on success and show only relevant failure excerpts.
- Last measured: 2026-12-04 (backend).
