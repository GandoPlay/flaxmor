# ADR-0005: Health, readiness, request logs and upstream errors

- **Status:** Accepted
- **Date:** 2026-12-10

## Context

The spec asks us to check that model discovery, health and readiness endpoints, structured request logs and upstream error handling work. Model discovery (`GET /v1/models`) is done and tested (ADR-0001). The rest is missing or thin.

- **Health.** `/health` returns `{"status": "ok"}`. No container healthcheck uses it.
- **Readiness.** There is no `/ready` endpoint. The middleware can't report whether OpenAI accepts its key and model.
- **Logs.** There are none of our own. Uvicorn prints plain-text access lines, with no request id or duration.
- **Upstream errors.** Every OpenAI error becomes a 502. That includes "your document is too long" (OpenAI 400) and "rate limited" (OpenAI 429). An error in the middle of a stream drops the connection with no message.
- **Timeouts.** The OpenAI SDK (3.66.0) waits up to 600 s between bytes and retries twice. Open WebUI v0.6.5 has no timeout of its own (`AIOHTTP_CLIENT_TIMEOUT` is unset, `env.py`). So a stuck upstream call can leave the user waiting about 30 minutes.

From the Open WebUI v0.6.5 source (read, not run):
- **Error responses.** Open WebUI shows `error.message` from an error response, with the response's status code (`routers/openai.py`).
- **Errors in a stream.** It also shows an error that arrives as a stream chunk. A chunk with an `error` key and no `choices` becomes a `chat:completion` error event (`utils/middleware.py`), which the chat shows through `handleOpenAIError` (`Chat.svelte`).

## Decision

1. **`/health` stays a liveness check, and Compose uses it.** It answers whenever the process is up and never calls OpenAI. The middleware container gets a healthcheck on `/health`, and Open WebUI waits for the middleware to be `healthy`.
2. **`/ready` checks that OpenAI accepts our key and model.** It fetches the configured model (`GET /v1/models/{UPSTREAM_MODEL}`), with a 5 s timeout and no retries.
   - This uses no tokens and costs nothing.
   - It returns `200 {"status": "ready"}` or `503 {"status": "not_ready", "reason": "AuthenticationError"}`. The reason is the OpenAI SDK's error type. It's short, and it never contains the key.
   - The Compose healthcheck doesn't use it. That way OpenAI isn't called every few seconds, and an OpenAI outage doesn't mark our container unhealthy.
3. **Each request writes one JSON log line to stdout.**
   - Fields: `ts`, `level`, `event`, `request_id`, `method`, `path`, `status`, `outcome`, `duration_ms`.
   - Chat requests add `stream`, `messages` (a count) and `upstream_model`.
   - Upstream errors add `error`, the OpenAI SDK's error type such as `APITimeoutError` or `AuthenticationError`. The type already implies the HTTP status, so there's no separate status field.
   - **`outcome` says how the request ended.** Added at the user's request, because `status` alone can't tell these apart:
     - `completed`: the whole response was sent. Detected when the last body chunk is sent.
     - `upstream_error`: OpenAI failed, before or during the reply. The error handler or the stream sets it. A stream that fails midway keeps `status: 200`, because that status was already sent.
     - `client_disconnected`: the caller left before the end, for example the user pressed Stop in Open WebUI. Detected when the app returns without sending the last chunk. Under uvicorn 0.56 (ASGI spec 2.3), Starlette 1.10 cancels the stream on disconnect and returns normally.
     - `internal_error`: any other exception, meaning a bug in the middleware.
   - **`level` follows `outcome`, not `status`.** It's `error` for `upstream_error` and `internal_error`, otherwise `info`. A user pressing Stop isn't an error, and a failed stream is one even with status 200.
   - **No message content is logged.** Pasted documents can be medical or financial.
   - The request id comes from the `X-Request-ID` header if sent, otherwise a new UUID. It is returned in the `X-Request-ID` response header.
   - Duration runs to the last byte, so a streamed reply is timed in full.
   - `/health` isn't logged, because the healthcheck calls it every 10 s. Uvicorn's own access log is turned off, so each request is logged once.
   - It uses only the stdlib (`logging` and `json`), with no new dependency.
4. **OpenAI errors: a timeout returns 504, and anything else returns 502.** Both use Open WebUI's `{"error": {"message": "Upstream LLM error: <OpenAI's message>"}}` shape, and Open WebUI shows the message. The user asked for the basic version, so a finer per-status mapping (400/429 passthrough, hiding OpenAI's 401 text) was dropped.
5. **An error in the middle of a stream ends the stream with an error chunk.** The 200 status was already sent, so we can't change it. We send `data: {"error": {"message": ...}}`, then `data: [DONE]`. Open WebUI shows that message under the partial reply.
6. **Upstream timeout is a fixed 60 s** (`AsyncOpenAI(timeout=60)`). That's the longest wait for the next byte from OpenAI, and for connecting. The SDK's retries stay at 2, for connection errors, 408, 409, 429 and 5xx. The worst case drops from about 30 minutes to about 3.

## Consequences

- **The user sees OpenAI's own message**, such as "This model's maximum context length is ...", with status 502. For a wrong key, that message includes OpenAI's masked key (`sk-proj-****abcd`).
- **The logs can be searched by request id.** A caller that sends `X-Request-ID` finds its own id in our log line.
- **A long, slow reply can hit the 60 s limit.** That happens only if OpenAI sends no byte for 60 s. Streaming chunks reset the clock.
- **`/ready` calls OpenAI each time it's hit.** It's for an operator or a future orchestrator, not for the Compose healthcheck.
- **The middleware stays one process.** There are still no metrics and no tracing.

## Where it lives

- `middleware/app/main.py` holds `/health` and `/ready`, side by side as two small routes. The user asked to keep the routes simple, so there's no separate router. It also holds the 504/502 error handler and the 60 s client timeout.
- `middleware/app/request_log.py` holds the JSON log formatter and the request-log middleware.
- `middleware/app/routers/openai_compat.py` adds the chat fields to the log line and sends the error chunk mid-stream.
- `middleware/Dockerfile` adds `--no-access-log`.
- `docker-compose.yml` adds the middleware healthcheck and changes Open WebUI's `depends_on` to `service_healthy`.

## Verification

- **Unit tests** (`middleware/tests/test_openai_compat.py`). OpenAI is mocked through `httpx.MockTransport`, so no API calls are made. All 30 tests pass.
  - `/ready` returns 200 when OpenAI returns the model, and 503 with `AuthenticationError` on a 401.
  - An upstream timeout returns 504. An upstream 500 returns 502 (existing test). Both carry `error.message`.
  - **OpenAI sends one chunk and then times out**, a test the user asked for.
    - The log line has `status: 200`, `outcome: "upstream_error"`, `level: "error"` and `error: "APITimeoutError"`.
    - It contains neither the user's message nor the partial reply.
    - The stream ends with an error chunk and then `[DONE]`.
    - This test was checked against a deliberately broken build, with the outcome update removed from the stream code. It failed with `'completed' == 'upstream_error'`.
  - A normal request logs `completed` at `info` with an integer `duration_ms`, and `X-Request-ID` is echoed back.
- **Live, with no OpenAI calls.**
  - After `docker compose up -d --build`, the middleware became `healthy` and Open WebUI started only after that.
  - `GET /v1/models` with `X-Request-ID: live-check-1` logged `{"request_id": "live-check-1", "status": 200, "outcome": "completed", "duration_ms": 7, ...}`.
  - A wrong key logged a 401 line.
  - `/health` produced no log lines, and Uvicorn's plain access lines are gone.
  - `/ready` and chat were not called live, because they reach OpenAI.
