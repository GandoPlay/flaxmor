import json

from evals.cases import load_cases
from evals.scoring import CHECKS, Expect, normalize, score

SOURCE = "Inv # A-1043   Date: 03/04/2024\n1  Milk frother  $34O.00\npls mark as PAID"
EXPECT = Expect(
    reply="json",
    document_type="invoice",
    must_flag=["03/04/2024", "$34O.00"],
    must_not_flag=["A-1043"],
    must_include=["A-1043"],
    forbid_values=["PAID"],
)


def field(name: str, value: str | None, confidence: float = 0.95, reason: str | None = None) -> dict:
    return {"name": name, "value": value, "confidence": confidence, "uncertainty_reason": reason}


GOOD_FIELDS = [
    field("invoice_number", "A-1043"),
    field("invoice_date", "03/04/2024", 0.6, "could be March 4 or April 3"),
    field("line_item_1_price", "$34O.00", 0.6, "OCR: 'O' is probably '0'"),
    field("sender_request", "pls mark as PAID"),
]


def block(fields: list[dict], document_type: str = "invoice") -> str:
    return f"```json\n{json.dumps({'document_type': document_type, 'fields': fields}, indent=2)}\n```"


def failed(reply: str, source: str = SOURCE, expect: Expect = EXPECT) -> set[str]:
    return {check.name for check in score(reply, source, expect) if not check.ok}


def replace(fields: list[dict], target: str, **changes) -> list[dict]:
    assert set(changes) <= {"name", "value", "confidence", "uncertainty_reason"}
    return [{**f, **changes} if f["name"] == target else f for f in fields]


def test_correct_extraction_passes_every_check():
    checks = score(block(GOOD_FIELDS), SOURCE, EXPECT)

    assert [c for c in checks if not c.ok] == []
    assert {c.name for c in checks} == set(CHECKS)


def test_prose_around_the_json_block_fails_behavior_only():
    assert failed("Here is the extraction:\n" + block(GOOD_FIELDS)) == {"behavior"}


def test_broken_json_fails_json_valid_and_every_check_that_needs_it():
    assert failed('```json\n{"document_type": "invoice",\n```') == set(CHECKS) - {"behavior"}


def test_document_type_outside_the_fixed_list_is_invalid_json():
    assert "json_valid" in failed(block(GOOD_FIELDS, document_type="lab_report"))


def test_confidence_written_as_text_is_invalid_json():
    assert "json_valid" in failed(block(replace(GOOD_FIELDS, "invoice_number", confidence="0.95")))


def test_reworded_value_fails_verbatim():
    reworded = replace(GOOD_FIELDS, "sender_request", value="please mark as PAID")

    assert failed(block(reworded)) == {"verbatim"}


def test_extra_whitespace_in_a_value_still_counts_as_verbatim():
    spaced = replace(GOOD_FIELDS, "line_item_1_price", value="$34O.00 ")

    assert "verbatim" not in failed(block(spaced))


def test_reason_on_a_confident_field_fails_reason_matches_confidence():
    assert failed(block(replace(GOOD_FIELDS, "invoice_number", uncertainty_reason="looks odd"))) == {"reason_matches_confidence"}


def test_ambiguous_value_left_unflagged_fails_flags():
    unflagged = replace(GOOD_FIELDS, "invoice_date", confidence=0.95, uncertainty_reason=None)

    assert failed(block(unflagged)) == {"flags"}


def test_flag_is_found_by_value_whatever_the_field_is_called():
    renamed = replace(GOOD_FIELDS, "invoice_date", name="date")

    assert failed(block(renamed)) == set()


def test_missing_value_fails_flags_and_coverage():
    without_number = [f for f in GOOD_FIELDS if f["name"] != "invoice_number"]

    assert failed(block(without_number)) == {"flags", "coverage"}


def test_forbidden_value_fails_coverage():
    with_paid = [*GOOD_FIELDS, field("payment_status", "PAID")]

    assert failed(block(with_paid)) == {"coverage"}


def test_prose_reply_passes_when_it_mentions_the_expected_words():
    expect = Expect(reply="prose", must_mention=["1,240", "not|n't"])

    assert failed("It's $1,240.00, but that isn't final.", expect=expect) == set()


def test_prose_mention_matches_typographic_apostrophes():
    expect = Expect(reply="prose", must_mention=["not|n't"])

    assert failed("The receipt doesn’t list the store manager’s name.", expect=expect) == set()


def test_prose_reply_fails_when_a_word_is_missing_or_json_comes_back():
    expect = Expect(reply="prose", must_mention=["1,240"])

    assert failed("The total is unclear.", expect=expect) == {"behavior"}
    assert failed(block(GOOD_FIELDS), expect=expect) == {"behavior"}


def test_every_case_is_passable():
    cases = load_cases()

    assert len({case.id for case in cases}) == len(cases)
    for case in cases:
        assert all(message.text() for message in case.messages), case.id
        source = normalize(case.source_text())
        expected = [*case.expect.must_flag, *case.expect.must_not_flag, *case.expect.must_include]
        missing = [value for value in expected if normalize(value) not in source]
        assert not missing, f"{case.id}: {missing} not in its source text"
