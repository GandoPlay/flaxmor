import json
import re
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from openai import APIError, AsyncStream
from openai.types import Model
from openai.types.chat import ChatCompletion, ChatCompletionChunk

from app.dependencies import OpenAIClientDep, SettingsDep, verify_api_key
from app.prompts import SYSTEM_PROMPT
from app.schemas import ChatCompletionRequest, ModelList

router = APIRouter(prefix="/v1", tags=["openai"], dependencies=[Depends(verify_api_key)])

JSON_BLOCK = re.compile(r"\s*```json[ \t]*\n(.*?)\n?```", re.DOTALL)
INCOMPLETE = "Upstream LLM error: incomplete extraction"


@router.get("/models")
async def list_models(settings: SettingsDep) -> ModelList:
    model = Model(id=settings.public_model_id, object="model", created=0, owned_by="flaxmor")
    return ModelList(data=[model])


@router.post("/chat/completions", response_model=None)
async def chat_completions(
    body: ChatCompletionRequest, request: Request, client: OpenAIClientDep, settings: SettingsDep
) -> ChatCompletion | StreamingResponse | JSONResponse:
    if body.model != settings.public_model_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Model '{body.model}' not found")

    log = request.state.log
    log.update(
        stream=body.stream, messages=len(body.messages), upstream_model=settings.upstream_model
    )
    result = await client.chat.completions.create(
        model=settings.upstream_model,
        messages=[{"role": "system", "content": SYSTEM_PROMPT}, *body.messages],
        stream=body.stream,
        extra_body=body.model_extra,
    )
    if body.stream:
        return StreamingResponse(_sse(result, log), media_type="text/event-stream")
    choice = result.choices[0] if result.choices else None
    if choice and _incomplete_extraction(choice.message.content or "", choice.finish_reason):
        log.update(outcome="incomplete_extraction")
        return JSONResponse({"error": {"message": INCOMPLETE}}, status.HTTP_502_BAD_GATEWAY)
    return result


def _incomplete_extraction(text: str, finish_reason: str | None) -> bool:
    """True for a ```json reply that was cut off or isn't the ADR-0002 shape. Prose isn't."""
    if not text.lstrip().startswith("```json"):
        return False
    match = JSON_BLOCK.match(text)
    if finish_reason != "stop" or not match:
        return True
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError:
        return True
    return not (
        isinstance(data, dict)
        and isinstance(data.get("document_type"), str)
        and isinstance(data.get("fields"), list)
    )


def _error_event(message: str) -> str:
    return f"data: {json.dumps({'error': {'message': message}})}\n\n"


async def _sse(stream: AsyncStream[ChatCompletionChunk], log: dict) -> AsyncIterator[str]:
    text, finish_reason = "", None
    try:
        async with stream:  # closes the upstream connection if Open WebUI disconnects
            async for chunk in stream:
                for choice in chunk.choices:
                    text += choice.delta.content or ""
                    finish_reason = choice.finish_reason or finish_reason
                yield f"data: {chunk.model_dump_json(exclude_unset=True)}\n\n"
    except APIError as exc:
        # The 200 status is already sent, so the error goes out as a final chunk.
        log.update(outcome="upstream_error", error=type(exc).__name__)
        yield _error_event(f"Upstream LLM error: {exc.message}")
    else:
        if _incomplete_extraction(text, finish_reason):
            log.update(outcome="incomplete_extraction")
            yield _error_event(INCOMPLETE)
    yield "data: [DONE]\n\n"
