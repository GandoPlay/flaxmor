# ADR-0006: Don't report an incomplete extraction as a success

- **Status:** Proposed
- **Date:** 2026-12-10

## Context

A code review of `main` at `fb8eb4d` reproduced this. An upstream stream ended right after `{"document_type":`. The middleware still sent `[DONE]` and logged `outcome: "completed"`. To the user and in the logs, a broken extraction looked like a finished one.

The cause is in the streaming code (ADR-0005, decision 5). It treats any stream that ends without an exception as complete. It never looks at OpenAI's `finish_reason`, and it never checks that the JSON block is whole. OpenAI marks a finished reply with `finish_reason: "stop"`. A reply cut off at the token limit has `"length"`. A stream that just stops has no finish reason at all.

## Decision

1. **An extraction counts as complete only when two things hold.** The upstream `finish_reason` is `"stop"`, and the reply is one closed ```json block that parses as a JSON object with `document_type` and a `fields` list. A reply is an extraction when it starts with ```json.
2. **An incomplete extraction ends with an error.**
   - In a stream, the 200 status and the partial JSON are already sent. So the middleware sends an error chunk before `[DONE]`, as in ADR-0005 decision 5, with the message "Upstream LLM error: incomplete extraction".
   - A non-streamed request gets a 502 with the same message.
   - The log line gets `outcome: "incomplete_extraction"` and `level: "error"`.
3. **Prose replies keep their current path.** Follow-up answers aren't checked, as the review asked.

## Consequences

- **Open WebUI shows an error under a cut-off JSON block**, instead of leaving it looking finished.
- **The middleware now reads the stream as it passes it on.** It keeps the reply text and the last finish reason, so it can check them at the end. Chunks are still forwarded as they arrive, with no extra delay.
- **The check is structural only.** It doesn't check `document_type` against the list of types, or confidence ranges. The evals measure those (ADR-0003).

## Where it lives

- `middleware/app/routers/openai_compat.py`, in the stream and non-stream paths.

## Verification

- Unit tests, with OpenAI mocked:
  - A stream that ends after `{"document_type":` with no finish reason ends with an error chunk. Its log line has `outcome: "incomplete_extraction"`.
  - A complete extraction with `finish_reason: "stop"` logs `completed` and has no error chunk.
