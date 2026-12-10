import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from openai import AsyncOpenAI

from app.config import Settings, get_settings

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_openai_client(request: Request) -> AsyncOpenAI:
    return request.app.state.openai_client


OpenAIClientDep = Annotated[AsyncOpenAI, Depends(get_openai_client)]


def verify_api_key(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())],
    settings: SettingsDep,
) -> None:
    expected = settings.middleware_api_key.get_secret_value()
    if not secrets.compare_digest(credentials.credentials, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")
