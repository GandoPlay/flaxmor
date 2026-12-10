import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from openai import APIError, AsyncStream
from openai.types import Model
from openai.types.chat import ChatCompletion, ChatCompletionChunk

from app.dependencies import OpenAIClientDep, SettingsDep, verify_api_key
from app.prompts import SYSTEM_PROMPT
from app.schemas import ChatCompletionRequest, ModelList

router = APIRouter(prefix="/v1", tags=["openai"], dependencies=[Depends(verify_api_key)])


@router.get("/models")
async def list_models(settings: SettingsDep) -> ModelList:
    model = Model(id=settings.public_model_id, object="model", created=0, owned_by="flaxmor")
    return ModelList(data=[model])


@router.post("/chat/completions", response_model=None)
async def chat_completions(
    body: ChatCompletionRequest, request: Request, client: OpenAIClientDep, settings: SettingsDep
) -> ChatCompletion | StreamingResponse:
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
    return result


async def _sse(stream: AsyncStream[ChatCompletionChunk], log: dict) -> AsyncIterator[str]:
    try:
        async with stream:  # closes the upstream connection if Open WebUI disconnects
            async for chunk in stream:
                yield f"data: {chunk.model_dump_json(exclude_unset=True)}\n\n"
    except APIError as exc:
        # The 200 status is already sent, so the error goes out as a final chunk.
        log.update(outcome="upstream_error", error=type(exc).__name__)
        error = {"error": {"message": f"Upstream LLM error: {exc.message}"}}
        yield f"data: {json.dumps(error)}\n\n"
    yield "data: [DONE]\n\n"
