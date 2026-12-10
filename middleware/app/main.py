from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from openai import APIError, APITimeoutError, AsyncOpenAI

from app.config import get_settings
from app.dependencies import OpenAIClientDep, SettingsDep
from app.request_log import RequestLogMiddleware
from app.routers import openai_compat


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.openai_client = AsyncOpenAI(
        api_key=settings.openai_api_key.get_secret_value(), timeout=60
    )
    yield
    await app.state.openai_client.close()


app = FastAPI(title="Flaxmor Middleware", lifespan=lifespan)
app.add_middleware(RequestLogMiddleware)
app.include_router(openai_compat.router)


@app.exception_handler(APIError)
async def upstream_error_handler(request: Request, exc: APIError) -> JSONResponse:
    request.state.log.update(outcome="upstream_error", error=type(exc).__name__)
    timed_out = isinstance(exc, APITimeoutError)
    return JSONResponse(
        status_code=status.HTTP_504_GATEWAY_TIMEOUT if timed_out else status.HTTP_502_BAD_GATEWAY,
        content={"error": {"message": f"Upstream LLM error: {exc.message}"}},
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready(client: OpenAIClientDep, settings: SettingsDep) -> JSONResponse:
    try:
        await client.with_options(timeout=5, max_retries=0).models.retrieve(settings.upstream_model)
    except APIError as exc:
        return JSONResponse({"status": "not_ready", "reason": type(exc).__name__}, status_code=503)
    return JSONResponse({"status": "ready"})
