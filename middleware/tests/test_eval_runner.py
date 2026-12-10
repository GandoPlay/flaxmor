import asyncio
import json

import httpx

from evals.cases import load_cases
from evals.run import run_case


def test_stream_error_event_is_recorded_as_a_failed_case():
    partial = {"choices": [{"index": 0, "delta": {"content": '```json\n{"document_type":'}}]}
    error = {"error": {"message": "Upstream LLM error: Request timed out."}}
    body = f"data: {json.dumps(partial)}\n\ndata: {json.dumps(error)}\n\ndata: [DONE]\n\n"
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=body))
    case = next(case for case in load_cases() if case.id == "receipt_ocr")

    async def run() -> dict:
        async with httpx.AsyncClient(transport=transport, base_url="http://middleware.test") as client:
            return await run_case(client, asyncio.Semaphore(1), case, run=0)

    result = asyncio.run(run())

    assert result["reply"].startswith('```json\n{"document_type":')
    assert "Request timed out" in result["reply"]
    assert not next(check for check in result["checks"] if check["name"] == "json_valid")["ok"]
