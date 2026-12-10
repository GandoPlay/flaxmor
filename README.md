# Flaxmor

Open WebUI (v0.6.5) is the chat UI. It talks only to the Flaxmor middleware, a FastAPI service that exposes an OpenAI-compatible API, adds the Flaxmor system prompt, and calls OpenAI. Open WebUI stores its data in Postgres and creates its own tables on first start.

```
Browser ─▶ Open WebUI :3000 ─▶ middleware :8000 (/v1/models, /v1/chat/completions) ─▶ OpenAI
                │
                └─▶ Postgres (volume: postgres-data)
```

## Run

```sh
cp .env.example .env   # then set OPENAI_API_KEY and the two change-me secrets
docker compose up -d --build
```

Open http://localhost:3000. The first account you sign up becomes the admin. Pick the `flaxmor` model and chat.

## Middleware development

```sh
cd middleware
uv sync
uv run pytest
```

- The system prompt is in `middleware/app/prompts/system.md`. Rebuild the middleware after editing it: `docker compose up -d --build middleware`.
- The OpenAI-compatible routes are in `middleware/app/routers/openai_compat.py`.
- Evals (ADR-0003) run against the live stack and cost API calls: `uv run python -m evals.run` from `middleware/`. Rebuild the middleware first if you changed the prompt.

## Operations

- `GET /health` reports that the process is up. Docker uses it as the middleware healthcheck.
- `GET /ready` reports whether OpenAI accepts the key and model. It uses a free model lookup and no tokens.
- `docker compose logs middleware` shows one JSON line per request: request id, status, `outcome`, duration. Message text is never logged.
- An OpenAI timeout (60 s) returns 504, and any other OpenAI error returns 502. A failure in the middle of a stream ends with an error chunk. See ADR-0005.

## Notes

- Env vars configure Open WebUI until an admin saves a setting in Admin › Settings. From then on Open WebUI uses the value saved in Postgres and ignores the env var (`ENABLE_PERSISTENT_CONFIG`). After saving connection settings in the UI, change them there, or reset with `docker compose down -v`. The reset deletes all chats and users.
- Decisions and context for contributors and agents are in [`docs/adr/`](docs/adr/README.md).
- Automatic chat titles and tags are turned off (ADR-0004), so chats stay "New Chat". Rename them by hand.
