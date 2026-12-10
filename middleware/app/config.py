from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    openai_api_key: SecretStr
    upstream_model: str
    middleware_api_key: SecretStr
    public_model_id: str = "flaxmor"


@lru_cache
def get_settings() -> Settings:
    return Settings()
