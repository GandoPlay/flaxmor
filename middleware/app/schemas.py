from typing import Any, Literal

from openai.types import Model
from pydantic import BaseModel, ConfigDict


class ModelList(BaseModel):
    object: Literal["list"] = "list"
    data: list[Model]


class ChatCompletionRequest(BaseModel):
    # Unknown fields (temperature, tools, ...) are kept and forwarded upstream.
    model_config = ConfigDict(extra="allow")

    model: str
    messages: list[dict[str, Any]]
    stream: bool = False
