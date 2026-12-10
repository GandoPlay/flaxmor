from pathlib import Path

from app.prompts import SYSTEM_PROMPT

DOC = Path(__file__).resolve().parents[2] / "SYSTEM_PROMPT.md"


def test_system_prompt_doc_contains_the_exact_prompt_the_middleware_loads():
    embedded = DOC.read_text().split("````markdown\n", 1)[1].rsplit("\n````", 1)[0]

    assert embedded == SYSTEM_PROMPT.strip()
