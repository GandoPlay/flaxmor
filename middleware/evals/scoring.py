import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

DocumentType = Literal[
    "invoice",
    "receipt",
    "email",
    "job_listing",
    "medical_report",
    "legal_clause",
    "meeting_notes",
    "personal_note",
    "other",
]
CHECKS = (
    "behavior",
    "json_valid",
    "document_type",
    "verbatim",
    "reason_matches_confidence",
    "flags",
    "coverage",
)
JSON_BLOCK = re.compile(r"```json[ \t]*\n(.*?)\n?```", re.DOTALL)


class ExtractedField(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str
    value: str | None
    confidence: float = Field(ge=0, le=1)
    uncertainty_reason: str | None

    @property
    def has_reason(self) -> bool:
        return bool(self.uncertainty_reason and self.uncertainty_reason.strip())


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    document_type: DocumentType
    fields: list[ExtractedField]


class Expect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply: Literal["json", "prose"]
    document_type: DocumentType | None = None
    must_flag: list[str] = []
    must_not_flag: list[str] = []
    must_include: list[str] = []
    forbid_values: list[str] = []
    must_mention: list[str] = []


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str = ""


def normalize(text: str) -> str:
    return " ".join(text.split())


def score(reply: str, source: str, expect: Expect) -> list[Check]:
    blocks = JSON_BLOCK.findall(reply)
    checks = [_behavior(reply, blocks, expect)]
    if expect.reply == "json":
        checks += _extraction_checks(blocks, source, expect)
    return checks


def _behavior(reply: str, blocks: list[str], expect: Expect) -> Check:
    if expect.reply == "json":
        prose = JSON_BLOCK.sub("", reply).strip()
        ok = len(blocks) == 1 and not prose
        return Check("behavior", ok, "" if ok else f"{len(blocks)} json blocks, {len(prose)} chars of prose")
    if blocks:
        return Check("behavior", False, "expected prose, got a json block")
    text = _plain_quotes(reply).lower()
    missing = [word for word in expect.must_mention if not any(alt.lower() in text for alt in word.split("|"))]
    return Check("behavior", not missing, f"missing {missing}" if missing else "")


def _extraction_checks(blocks: list[str], source: str, expect: Expect) -> list[Check]:
    extraction, error = _parse(blocks)
    if extraction is None:
        return [Check("json_valid", False, error), *_all_failed(expect, "no valid json")]

    fields = extraction.fields
    checks = [Check("json_valid", True)]
    if expect.document_type:
        got = extraction.document_type
        checks.append(Check("document_type", got == expect.document_type, f"got {got}"))

    reworded = [f.value for f in fields if f.value is not None and normalize(f.value) not in normalize(source)]
    checks.append(Check("verbatim", not reworded, f"not in source: {reworded}" if reworded else ""))

    mismatched = [f.name for f in fields if (f.confidence >= 0.9) == f.has_reason]
    checks.append(
        Check("reason_matches_confidence", not mismatched, f"mismatched: {mismatched}" if mismatched else "")
    )

    for value in expect.must_flag:
        holders = _holding(fields, value)
        ok = any(f.confidence < 0.9 and f.has_reason for f in holders)
        checks.append(Check("flags", ok, "" if ok else f"{value!r} {'not flagged' if holders else 'not found'}"))
    for value in expect.must_not_flag:
        holders = _holding(fields, value)
        ok = bool(holders) and all(f.confidence >= 0.9 for f in holders)
        checks.append(Check("flags", ok, "" if ok else f"{value!r} {'wrongly flagged' if holders else 'not found'}"))

    for value in expect.must_include:
        ok = bool(_holding(fields, value))
        checks.append(Check("coverage", ok, "" if ok else f"{value!r} not extracted"))
    for value in expect.forbid_values:
        ok = not any(f.value is not None and normalize(f.value) == normalize(value) for f in fields)
        checks.append(Check("coverage", ok, "" if ok else f"forbidden value {value!r} extracted"))
    return checks


def _parse(blocks: list[str]) -> tuple[Extraction | None, str]:
    if len(blocks) != 1:
        return None, f"{len(blocks)} json blocks"
    try:
        return Extraction.model_validate_json(blocks[0]), ""
    except ValidationError as exc:
        return None, f"{exc.error_count()} validation errors: {exc.errors()[0]['msg']}"


def _all_failed(expect: Expect, reason: str) -> list[Check]:
    names = ["verbatim", "reason_matches_confidence"]
    if expect.document_type:
        names.insert(0, "document_type")
    names += ["flags"] * (len(expect.must_flag) + len(expect.must_not_flag))
    names += ["coverage"] * (len(expect.must_include) + len(expect.forbid_values))
    return [Check(name, False, reason) for name in names]


def _plain_quotes(text: str) -> str:
    return text.translate(str.maketrans("‘’“”", "''\"\""))


def _holding(fields: list[ExtractedField], value: str) -> list[ExtractedField]:
    return [f for f in fields if f.value is not None and normalize(value) in normalize(f.value)]
