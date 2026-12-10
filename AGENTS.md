# Flaxmor: agent guide

**Start here.** Read [`docs/adr/README.md`](docs/adr/README.md) and every ADR it lists, in order. They are the source of truth for what is built and why. Then read [`tasks/todo.md`](tasks/todo.md) for work in progress.

## What this is

The user pastes a messy document into Open WebUI. Our FastAPI middleware extracts it into JSON and streams that back. The user can then ask follow-up questions about it. Open WebUI v0.6.5 talks only to the middleware, and the middleware calls OpenAI.

## Layout

- `docker-compose.yml` runs Postgres, the middleware and Open WebUI.
- `middleware/app/` holds the FastAPI service.
- `middleware/app/prompts/system.md` is the extraction system prompt (ADR-0002).
- `SYSTEM_PROMPT.md` is the reviewer-facing copy of that prompt, with its rationale. When you edit `system.md`, update the copy too. `tests/test_system_prompt_doc.py` fails if they differ.
- `docs/claude-log/` holds the Claude Code conversation that built this repo.
- `middleware/tests/` holds the unit tests, which mock OpenAI at the HTTP layer.
- `middleware/evals/` holds the evals against the real model: cases, documents, scorer, runner and results.
- `docs/adr/` holds the architecture decision records.
- `tasks/todo.md` holds the current plan and checklist.

## Commands

- Run the stack: `cp .env.example .env`, fill in the values, then `docker compose up -d --build`. The UI is at http://localhost:3000.
- Run the tests: `cd middleware && uv run pytest`. They're offline, and OpenAI is mocked.
- Run the evals: `cd middleware && uv run python -m evals.run`. They need the stack running and a real OpenAI key. Results go to `middleware/evals/results/`.

## Rules

- **ADRs.** Each architectural decision gets an ADR, written per `docs/adr/README.md`. Add it to the index in the same change. Never rewrite an accepted decision. Supersede it with a new ADR.
- **Verify Open WebUI behavior.** Open WebUI is pinned to v0.6.5. Before relying on how it behaves, check its source at that tag (`gh api repos/open-webui/open-webui/contents/<path>?ref=v0.6.5`).
- **Secrets.** `.env` is never committed. `MIDDLEWARE_API_KEY` is a random shared secret between Open WebUI and the middleware, not the OpenAI key.
