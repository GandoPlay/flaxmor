# ADR-0001: Baseline: Open WebUI → FastAPI middleware → OpenAI

- **Status:** Accepted
- **Date:** 2026-12-10

## Context

We need a chat UI on top of our own backend, so the LLM behavior (prompts, routing, validation) lives in code we control. The constraints are Open WebUI 0.6.5, Postgres with a persistent volume, Python 3.11+, FastAPI and the OpenAI SDK.

According to the Open WebUI docs ("Starting with OpenAI-compatible"), a backend must expose `POST /v1/chat/completions` (required) and `GET /v1/models` (recommended, used to discover models).

## Decision

1. **Open WebUI v0.6.5 is the UI.** It is pinned to `ghcr.io/open-webui/open-webui:v0.6.5`. It sees the middleware as its only OpenAI-compatible connection, through `OPENAI_API_BASE_URL=http://middleware:8000/v1`. The Ollama connection is disabled (`ENABLE_OLLAMA_API=false`).
2. **Postgres belongs to Open WebUI.** Postgres 16 runs on the named volume `postgres-data`. Open WebUI connects through `DATABASE_URL` and creates and migrates its own schema. The middleware has no database. A second volume, `open-webui-data`, holds Open WebUI's uploads, vector store and generated secret key.
3. **The middleware is an OpenAI-compatible FastAPI service** with `GET /v1/models`, `POST /v1/chat/completions` and `GET /health`. It calls OpenAI through one `AsyncOpenAI` client that is created at app startup.
4. **There is one public model, `flaxmor`.** The middleware maps it to `UPSTREAM_MODEL`.
   - Users see the product name, and we can change the upstream model without touching Open WebUI.
   - Open WebUI rewrites some parameters for IDs that start with `o1`, `o3` or `gpt-5`. A neutral ID avoids that.
   - Requests for any other model ID get a 404.
5. **Request fields pass through.** The middleware reads only `model`, `messages` and `stream`. Every other field goes to OpenAI unchanged through the SDK's `extra_body`.
6. **A shared secret protects the middleware.** Open WebUI sends `Authorization: Bearer $MIDDLEWARE_API_KEY`, and the middleware compares it in constant time. This random secret is separate from `OPENAI_API_KEY`.
7. **Upstream errors return `502 {"error": {"message": ...}}`.** Open WebUI 0.6.5 reads `error.message` and shows it to the user.
8. **Tooling.** The project uses uv (`pyproject.toml` and `uv.lock`). The image is `python:3.12-slim`. Tests run a real `AsyncOpenAI` client against an `httpx.MockTransport`, so only the network is fake.

## Consequences

- **Saved settings override env.** Env vars configure Open WebUI until an admin saves a setting in Admin › Settings. From then on the value in Postgres wins (`ENABLE_PERSISTENT_CONFIG`, default true). This was verified in `backend/open_webui/config.py` at tag v0.6.5: `PersistentConfig` writes to the database only in `save()`.
- **Open WebUI's background requests come here too.** Title, tag and query generation use the same `/v1/chat/completions` endpoint. Their default templates start with `### Task:`. ADR-0003 handles this.
- **An extra model appears in the picker.** Open WebUI also lists its built-in `arena-model`. Set `ENABLE_EVALUATION_ARENA_MODELS=false` to hide it.
- **SDK version.** The lock resolved `openai` 3.66.0. The parts we use were checked against 3.x: `chat.completions.create(extra_body=...)`, `AsyncStream`, `openai.types.Model` and `APIError.message`.
- **A past setup mistake.** A real OpenAI key was once pasted into `MIDDLEWARE_API_KEY`. `.env.example` now says it must be a random string.

## Where it lives

- `docker-compose.yml` defines the postgres, middleware and open-webui services and both volumes.
- `.env.example` lists the env vars. Copy it to `.env`, which is gitignored.
- `middleware/app/main.py` creates the app and the OpenAI client at startup, and holds the upstream error handler and `/health`.
- `middleware/app/routers/openai_compat.py` has the `/v1/*` routes.
- `middleware/app/dependencies.py` provides the settings, the OpenAI client and the Bearer check.
- `middleware/app/config.py` reads settings from env.
- `middleware/tests/test_openai_compat.py` holds the tests.

## Verification

- `cd middleware && uv run pytest`
- `docker compose up -d --build`, then:
  - `curl -H "Authorization: Bearer $MIDDLEWARE_API_KEY" localhost:8000/v1/models` returns `flaxmor`.
  - Postgres has Open WebUI's tables (23 on first boot, including `user`, `chat` and `alembic_version`).
  - Users survive `docker compose down` followed by `up`.
  - A real chat answer streams back and ends with `data: [DONE]`.
