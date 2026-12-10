from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from evals.scoring import Expect

HERE = Path(__file__).parent
DOCUMENTS = HERE / "documents"
CASES_FILE = HERE / "cases.yaml"


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str | None = None
    file: str | None = None

    def text(self) -> str:
        parts = [self.content, (DOCUMENTS / self.file).read_text() if self.file else None]
        return "\n\n".join(part for part in parts if part)


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    messages: list[Message]
    expect: Expect

    def chat(self) -> list[dict[str, str]]:
        return [{"role": message.role, "content": message.text()} for message in self.messages]

    def source_text(self) -> str:
        return "\n\n".join(message.text() for message in self.messages if message.role == "user")


def load_cases() -> list[Case]:
    return [Case.model_validate(raw) for raw in yaml.safe_load(CASES_FILE.read_text())]
