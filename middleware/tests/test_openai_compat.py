import io
import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import AsyncOpenAI

from app.config import Settings, get_settings
from app.dependencies import get_openai_client
from app.main import app
from app.prompts import SYSTEM_PROMPT
from app.request_log import JsonFormatter, logger

API_KEY = "test-key"
SSE = {"content-type": "text/event-stream"}
AUTH = {"Authorization": f"Bearer {API_KEY}"}
UPSTREAM_MODEL = "upstream-model"

COMPLETION = {
    "id": "chatcmpl-1",
    "object": "chat.completion",
    "created": 0,
    "model": UPSTREAM_MODEL,
    "choices": [
        {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "Hi!"}}
    ],
}


def sse_chunk(delta: str, finish_reason: str | None = None) -> bytes:
    chunk = {
        "id": "chatcmpl-1",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": UPSTREAM_MODEL,
        "choices": [{"index": 0, "delta": {"content": delta}, "finish_reason": finish_reason}],
    }
    return f"data: {json.dumps(chunk)}\n\n".encode()


def sse_body(*deltas: str) -> bytes:
    return b"".join(map(sse_chunk, deltas)) + b"data: [DONE]\n\n"


class OneChunkThenTimeout(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield sse_chunk("partial reply text")
        raise httpx.ReadTimeout("upstream stalled")


class FakeUpstream:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.response: httpx.Response | Exception = httpx.Response(200, json=COMPLETION)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content or "{}"))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


@pytest.fixture
def upstream() -> FakeUpstream:
    return FakeUpstream()


@pytest.fixture
def client(upstream: FakeUpstream):
    openai_client = AsyncOpenAI(
        api_key="sk-test",
        base_url="http://upstream.test/v1",
        max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(upstream)),
    )
    settings = Settings(
        openai_api_key="sk-test", upstream_model=UPSTREAM_MODEL, middleware_api_key=API_KEY
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_openai_client] = lambda: openai_client
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def log_lines():
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    yield lambda: [json.loads(line) for line in buffer.getvalue().splitlines()]
    logger.removeHandler(handler)


def chat(client: TestClient, **body) -> httpx.Response:
    payload = {"model": "flaxmor", "messages": [{"role": "user", "content": "Hello"}], **body}
    return client.post("/v1/chat/completions", headers=AUTH, json=payload)


def test_lists_the_public_model(client):
    response = client.get("/v1/models", headers=AUTH)

    assert response.status_code == 200
    assert [model["id"] for model in response.json()["data"]] == ["flaxmor"]


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_rejects_missing_or_wrong_api_key(client, headers):
    assert client.get("/v1/models", headers=headers).status_code == 401


def test_chat_forwards_params_to_upstream_model(client, upstream):
    response = chat(client, temperature=0.2)

    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "Hi!"
    sent = upstream.requests[0]
    assert sent["model"] == UPSTREAM_MODEL
    assert sent["temperature"] == 0.2


def test_system_prompt_is_prepended_and_history_is_forwarded_unchanged(client, upstream):
    history = [
        {"role": "system", "content": "User-level system prompt set in Open WebUI"},
        {"role": "user", "content": "Inv # A-1043  Date: 03/04/2024"},
        {"role": "assistant", "content": '```json\n{"document_type": "invoice", "fields": []}\n```'},
        {"role": "user", "content": "what's the invoice number?"},
    ]

    chat(client, messages=history)

    assert upstream.requests[0]["messages"] == [{"role": "system", "content": SYSTEM_PROMPT}, *history]


def test_system_prompt_is_the_extraction_prompt():
    assert SYSTEM_PROMPT.startswith("You are Flaxmor, a structured data extractor.")


def test_chat_streams_sse_ending_with_done(client, upstream):
    upstream.response = httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content=sse_body("Hel", "lo")
    )

    response = chat(client, stream=True)

    assert response.headers["content-type"].startswith("text/event-stream")
    events = [line.removeprefix("data: ") for line in response.text.splitlines() if line]
    assert events[-1] == "[DONE]"
    text = "".join(json.loads(event)["choices"][0]["delta"]["content"] for event in events[:-1])
    assert text == "Hello"
    assert upstream.requests[0]["stream"] is True


def test_unknown_model_returns_404(client, upstream):
    assert chat(client, model="gpt-4o").status_code == 404
    assert upstream.requests == []


def test_upstream_error_returns_502_with_openai_shaped_error(client, upstream):
    upstream.response = httpx.Response(500, json={"error": {"message": "boom"}})

    response = chat(client)

    assert response.status_code == 502
    assert "boom" in response.json()["error"]["message"]


def test_upstream_timeout_returns_504(client, upstream):
    upstream.response = httpx.ReadTimeout("upstream stalled")

    response = chat(client)

    assert response.status_code == 504
    assert "Upstream LLM error" in response.json()["error"]["message"]


def test_stream_that_times_out_after_a_chunk_logs_an_upstream_error(client, upstream, log_lines):
    upstream.response = httpx.Response(
        200, headers={"content-type": "text/event-stream"}, stream=OneChunkThenTimeout()
    )

    pasted = [{"role": "user", "content": "PATIENT: Jane Roe, DOB 07/02/1981"}]

    response = chat(client, stream=True, messages=pasted)

    [line] = log_lines()
    assert response.status_code == 200
    assert line["status"] == 200
    assert line["outcome"] == "upstream_error"
    assert line["level"] == "error"
    assert line["error"] == "APITimeoutError"
    assert "Jane Roe" not in json.dumps(line)
    assert "partial reply" not in json.dumps(line)
    events = [event.removeprefix("data: ") for event in response.text.splitlines() if event]
    assert "Upstream LLM error" in json.loads(events[-2])["error"]["message"]
    assert events[-1] == "[DONE]"


def test_completed_request_is_logged_and_echoes_the_request_id(client, log_lines):
    response = client.get("/v1/models", headers={**AUTH, "X-Request-ID": "req-123"})

    [line] = log_lines()
    assert response.headers["x-request-id"] == "req-123"
    assert line["request_id"] == "req-123"
    assert (line["status"], line["outcome"], line["level"]) == (200, "completed", "info")
    assert isinstance(line["duration_ms"], int)


def test_ready_when_openai_returns_the_model(client, upstream):
    upstream.response = httpx.Response(
        200, json={"id": UPSTREAM_MODEL, "object": "model", "created": 0, "owned_by": "openai"}
    )

    response = client.get("/ready")

    assert (response.status_code, response.json()) == (200, {"status": "ready"})


def test_not_ready_when_openai_rejects_the_key(client, upstream):
    upstream.response = httpx.Response(401, json={"error": {"message": "Incorrect API key"}})

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "reason": "AuthenticationError"}


def test_stream_cut_off_mid_extraction_ends_with_an_error(client, upstream, log_lines):
    body = sse_chunk('```json\n{"document_type":') + b"data: [DONE]\n\n"
    upstream.response = httpx.Response(200, headers=SSE, content=body)

    response = chat(client, stream=True)

    [line] = log_lines()
    events = [event.removeprefix("data: ") for event in response.text.splitlines() if event]
    assert json.loads(events[-2])["error"]["message"] == "Upstream LLM error: incomplete extraction"
    assert events[-1] == "[DONE]"
    assert (line["outcome"], line["level"]) == ("incomplete_extraction", "error")


def test_complete_extraction_stream_is_logged_as_completed(client, upstream, log_lines):
    block = '```json\n{\n  "document_type": "receipt",\n  "fields": []\n}\n```'
    body = sse_chunk(block[:20]) + sse_chunk(block[20:], finish_reason="stop") + b"data: [DONE]\n\n"
    upstream.response = httpx.Response(200, headers=SSE, content=body)

    response = chat(client, stream=True)

    [line] = log_lines()
    assert '"error"' not in response.text
    assert (line["outcome"], line["level"]) == ("completed", "info")
