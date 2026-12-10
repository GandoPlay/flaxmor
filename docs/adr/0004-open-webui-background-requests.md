# ADR-0004: Turn off Open WebUI's automatic titles and tags

- **Status:** Accepted
- **Date:** 2026-12-10

## Context

Open WebUI v0.6.5 sends its own background requests to the chat model. They generate the chat title and tags, and search queries when a file is attached. All of them go to our `flaxmor` model, because no separate task model is configured (`TASK_MODEL_EXTERNAL` is empty). The middleware prepends the extraction prompt to every request (ADR-0002), so these requests get extracted like a pasted document.

From the v0.6.5 source (read, not run):
- **The request.** `routers/tasks.py` sends one user message built from a template. The title, tags, search query, image prompt and autocomplete templates all start with `### Task:` (`config.py`).
- **Reading the reply.** `utils/middleware.py` takes the text between the first `{` and the last `}` and reads `.get("title")` or `.get("tags")`. An extraction has neither key. **Inferred result:** each title request costs a model call and the chat stays "New Chat". Tag requests cost a call and add no tags. This was not observed live.

## Decision

1. **Turn off title and tag generation for the local demo.** In `docker-compose.yml`, Open WebUI gets `ENABLE_TITLE_GENERATION=false` and `ENABLE_TAGS_GENERATION=false`. With these off, `routers/tasks.py` returns early and never calls the model.
2. **Keep prepending the system prompt to every chat completion request**, as the spec says. The middleware has no special case for Open WebUI's background requests.

This is the user's decision (2026-12-10). It replaces an earlier draft that skipped the prompt for messages starting with `### Task:`.

**Alternatives considered:**

| Option | Why not chosen |
|---|---|
| Skip the prompt for messages that start with `### Task:` | Titles and tags would work. But it bends the spec's "every request" rule and relies on guessing from message text. |
| Expose a second, prompt-free model and set `TASK_MODEL_EXTERNAL` to it | No guessing from message text. But the second model shows up in every user's model picker. |

## Consequences

- **Every chat is titled "New Chat" and has no tags.** The frontend still asks for a title (`background_tasks.title_generation` defaults to true in `Chat.svelte`). The server answers "Title generation is disabled", so the title keeps its initial value. Users can rename chats by hand.
- **No model calls are spent on titles or tags.**
- **Attaching a file still causes one background call.** Open WebUI asks for search queries (`ENABLE_RETRIEVAL_QUERY_GENERATION` defaults to true). That call gets extracted, Open WebUI finds no `queries` key, and it searches with the user's own message instead (`chat_completion_files_handler`). Retrieval still works, at the cost of one wasted call.
- **These are persistent settings.** Open WebUI reads the env values only while no admin has saved task settings in the UI. If an admin saves **Admin › Settings › Interface**, the saved values win. When this ADR was written, nothing was saved (`config` table, no `task` key).
- **The middleware code doesn't change.**

## Where it lives

- `docker-compose.yml`, in the `open-webui` service's environment.

## Verification

- Inside the running Open WebUI container, `ENABLE_TITLE_GENERATION.value` and `ENABLE_TAGS_GENERATION.value` are both `False`. That checks the effective values after any persistent config is applied.
- Live check (piece 6, needs the API key and the user's go-ahead): a new chat stays "New Chat", and the middleware log shows one request per user message and none for titles.
