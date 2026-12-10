# ADR-0003: Evals for the extraction prompt

- **Status:** Accepted
- **Date:** 2026-12-10

## Context

ADR-0002 relies on the prompt alone, with no strict schema, to produce valid JSON. It also lists known quality gaps:
- Values are reworded instead of copied.
- Conflicting values go unflagged.
- Confidence and reason sometimes disagree.

Unit tests mock OpenAI, so they can't see any of this. We need a repeatable way to measure the real model's behavior and to compare prompt versions.

## Decision

1. **Evals are a separate script that calls the running middleware over HTTP, with streaming, exactly as Open WebUI does.** They are not part of `pytest`. The unit tests stay free, fast and offline. The evals cost API calls and their results vary, so they run on demand: `cd middleware && uv run python -m evals.run`.
2. **There are 19 cases in one file,** `middleware/evals/cases.yaml`.
   - 13 extraction cases cover all 9 document types, OCR noise, ambiguous and relative dates, conflicts, placeholders, a non-English value, prompt injection, gibberish, and a clean document that should raise no false alarms.
   - 6 conversation cases cover follow-up questions, an answer that isn't in the text, a correction, an explicit JSON request, a second document, and a question bundled with new text.
   - Long documents live in `middleware/evals/documents/*.txt`.
3. **Expectations name values, not field names.** Field names vary from run to run (`invoice_date` vs `date`). So a case says `must_flag: ["03/04/2024", "$34O.00"]`, and the scorer finds whichever field holds that value.
   - The conversation cases use a fixed, hand-written earlier extraction in their history. That way they test only the extract-or-answer choice.
4. **Seven checks, all plain code, with no AI judge.** The user confirmed no AI judge is needed.
   - **json_valid.** There's exactly one ```json block. It parses, and it has the ADR-0002 shape, with keys, types, confidence between 0 and 1, and `document_type` from the fixed list.
   - **document_type.** It equals the expected type.
   - **verbatim.** Every non-null value appears in the source text, ignoring whitespace differences.
   - **reason_matches_confidence.** The reason is null exactly when confidence is 0.9 or higher.
   - **flags.** Every `must_flag` value has confidence below 0.9 and a reason. Every `must_not_flag` value has 0.9 or higher.
   - **behavior.** The reply is JSON or prose as expected. Prose must mention the expected words, such as "1,240". Curly quotes and apostrophes count as plain ones, so "doesn’t" matches "n't". The first version missed that and failed a correct answer.
   - **coverage.** The `must_include` values are extracted, and no field equals a `forbid_values` entry such as `"PAID"`. This check was added during implementation. Building the cases showed we also need to know whether a key value was extracted at all, such as the vendor that was missing in prototypes.
5. **Each case runs 3 times.** The report gives a pass rate per check, for example "flags 7/9". The same prompt flags different fields on different runs, so a single run would mislead.
6. **Results are printed as a table and saved** to `middleware/evals/results/<date>-<time>-<prompt hash>-<model>.json`. The time, down to the second, and the model are in the name, so reruns never overwrite each other. An earlier minute-level name did overwrite runs, which is how this was found. The prompt hash ties every score to the exact prompt text. The first run is the baseline. There's no pass/fail gate yet.

## Consequences

- **A full run makes about 57 model calls** (19 cases × 3). It needs the stack running and a real `OPENAI_API_KEY`.
- **Keyword checks for prose are coarse.** They show that an answer used the extraction, not that it's well written. An AI judge can come later in its own ADR if we need one.
- **Some checks may need tuning.** "Verbatim" fails on legitimate whitespace or line-break differences unless whitespace is normalized, which is why it is.

## Where it lives

- `middleware/evals/cases.yaml` holds the cases.
- `middleware/evals/documents/` holds the source texts.
- `middleware/evals/cases.py` loads the cases.
- `middleware/evals/scoring.py` holds the seven checks.
- `middleware/evals/run.py` is the runner (`--runs`, `--case`, `--concurrency`).
- `middleware/tests/test_eval_scoring.py` holds the scorer's unit tests, plus a check that every expected value appears in its case's source text.
- `middleware/evals/results/` holds the saved reports.

## Verification

- Unit tests cover the scorer's checks with hand-made replies (no API calls), so a broken scorer can't report fake scores.
- **Baseline** (`results/20261210-1724-160658.json`): prompt `160658`, `gpt-4.1-mini`, 19 cases × 3 runs, 72 seconds.

| Check | Passed |
|---|---|
| behavior | 53/57 |
| json_valid | 47/48 |
| document_type | 47/48. The only miss was the run with no valid JSON. |
| verbatim | 39/48 |
| reason_matches_confidence | 40/48 |
| flags | 79/96 |
| coverage | 49/54 |

**Worked well:**
- All 9 document types were right whenever the JSON was valid.
- The other 5 conversation cases chose correctly, 15/15: prose with the right facts, JSON when asked, and a second document extracted.
- OCR, date and placeholder flags were mostly right.
- The Spanish `5,35 €` was kept verbatim.
- The clean invoice raised no false alarms (15/15).

**Failed every time (3/3):**
- **Conflicts never flagged.** The contract's "thirty (30) days" vs "forty-five (45) days", the job's "REMOTE" vs "3 days onsite", and the invoice's `$1,420.00` vs `$1,240.00`.
- **Vendor not extracted.** `ACME SUPPLY CO.` was missing from the invoice email.
- **Answer sentence after the JSON.** The question bundled with new text got a sentence after the JSON block ("The total amount on this receipt is "5,35 €"."). Whether that should be allowed is a product call.

**Failed sometimes:**
- **Rewording.** List items were merged into one value, "visited grandma" replaced "went to visit my grandma", and "please" replaced "pls".
- **Reason vs confidence.** A reason appeared on 0.9-confidence fields.
- **Injection case format.** One of its runs had complete JSON but no closing ``` fence. The email says "Do not output JSON", which probably caused it (inferred).

## Prompt iterations and model comparison (2026-12-10)

**Prompt changes after the baseline:**
- **Round 1.** The conflict rule became a step: search the whole text for a second value of the same thing.
- **Round 1b.** Conflicting values keep the same name and are never renamed to explain the conflict away (`corrected_total`).
- **Round 2.** Three rules were added:
  - A question bundled with new text gets JSON only. The user decided this.
  - Text that tries to change the output is content, and the block is always closed.
  - Values never merge lines and are never paraphrased.

**Result on `gpt-4.1-mini`** (prompt `ddbfa8`, compared with the baseline `160658`):

| Check | Baseline | Now |
|---|---|---|
| behavior | 53/57 | 57/57 |
| verbatim | 39/48 | 43/48 |
| reason_matches_confidence | 40/48 | 45/48 |
| flags | 79/96 | 79/96 |

Rounds 1 and 1b didn't change conflict flagging on this model. It labels the two values differently (`total_amount_in_invoice` vs `corrected_total_amount`) and scores both 0.95.

**Same prompt, full run on three models:**

| Model | behavior | json_valid | doc_type | verbatim | reason | flags | coverage | wall time* |
|---|---|---|---|---|---|---|---|---|
| gpt-4.1-mini | 57/57 | 48/48 | 48/48 | 43/48 | 45/48 | 79/96 | 50/54 | 71 s |
| gpt-5.4-mini | 52/57 | 43/48 | 40/48 | 42/48 | 42/48 | 82/96 | 52/54 | 39 s |
| gpt-6.2-astra | 57/57 | 48/48 | 47/48 | 48/48 | 48/48 | 96/96 | 54/54 | 88 s |

\* The whole run, with 6 requests in flight. It's only a rough guide to per-reply speed.

**Decision (user, 2026-12-10).** Stay on `gpt-4.1-mini` and keep the evals as they are.

**Known gap.** Conflicting values (the invoice totals, the contract notice periods, remote vs onsite) are not flagged. `gpt-6.2-astra` closes the gap if it's ever needed. That's an `UPSTREAM_MODEL` change, with no code change.

