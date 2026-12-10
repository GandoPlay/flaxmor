# v1: Document extraction + follow-ups

Protocol: one piece at a time. Show the ADR + key code, wait for **next**, then implement, test, and show the following piece.

- [x] 1. ADR setup + ADR-0001 baseline (docs only): `docs/adr/` index, ADR-0001 for the v0 stack, root `AGENTS.md` + `CLAUDE.md` pointing agents at the ADRs
- [x] 2. ADR-0002 one system prompt (`app/prompts/system.md`), prepended to every request; the prompt chooses extract (```json block) vs follow-up (prose); fixed 9 document types; no strict schema; unit tests
- [x] 3. ADR-0003 evals (moved up: ADR-0002 relies on them): 19 cases (13 extraction, 6 conversation), runner against the live middleware, score table
- [x] 4. ADR-0004 turn off Open WebUI's automatic titles and tags (compose env); the prompt stays on every request
- [x] 5. ADR-0005 operability: `/health`, `/ready`, JSON request logs, upstream error handling, compose healthchecks, unit tests
- [x] 7. ADR-0006 incomplete extraction (review P1): check `finish_reason` and the JSON block before reporting success; prose path unchanged
- [x] 8. Conflict flags (review P1): won't do. User decision, a take-home task kept simple, with no more eval runs. The known gap stays documented in ADR-0003.
- [ ] 6. End to end in Open WebUI: paste → streamed JSON → follow-up, chat stays "New Chat" with no title/tag calls; refresh ADR index

## v0 (done)

Open WebUI 0.6.5 → FastAPI middleware → OpenAI, Postgres volume. See `docs/adr/0001-baseline-architecture.md`.

## Review

- Piece 1: wrote `docs/adr/README.md` (index + rules), ADR-0001, `AGENTS.md`, `CLAUDE.md` (`@AGENTS.md`). Fixed the README note on persistent config: Open WebUI writes a setting to Postgres only when an admin saves it in the UI (`PersistentConfig.save()` at v0.6.5), not on first boot.
- Piece 2: ADR-0002 accepted. Prompt moved to `middleware/app/prompts/system.md` (old `prompts.py` removed). 9 unit tests pass. Live streamed extraction + follow-up through the middleware container worked; flagging gaps (OCR value, conflicting totals) left to the evals.
- Piece 3: ADR-0003 accepted. 19 cases, 7 checks (added `coverage`), runner + scorer, 24 unit tests pass. Baseline `evals/results/20261210-1724-160658.json`: flags 79/96, verbatim 39/48, coverage 49/54; conflicts never flagged, vendor missed, bundled question gets an answer sentence after the JSON.
- Prompt fixes (rounds 1, 1b, 2), prompt `ddbfa8` on `gpt-4.1-mini`: behavior 57/57, verbatim 43/48, reason 45/48, flags 79/96 (conflicts unchanged). Model comparison recorded in ADR-0003. User kept `gpt-4.1-mini`. Fixed two eval tool bugs (curly apostrophes, result files overwriting each other).
- Piece 4: ADR-0004 accepted (user decision): `ENABLE_TITLE_GENERATION=false`, `ENABLE_TAGS_GENERATION=false` on open-webui; no middleware change. Verified effective values are `False` inside the container. Chats stay "New Chat" (frontend still asks; server declines).
- Piece 5: ADR-0005 accepted, basic version per the user. `/ready` (free model lookup), one JSON log line per request with `outcome` (completed / upstream_error / client_disconnected / internal_error), timeout 504 vs other upstream errors 502, error chunk mid-stream, fixed 60 s timeout, middleware healthcheck + Open WebUI waits for healthy. 30 unit tests pass (incl. user's chunk-then-timeout log test, checked against a broken build). Live check with no OpenAI calls: healthy, JSON lines, request id echoed.
- Review fixes (pasted review of `fb8eb4d`): eval runner records a stream error event as a failed case instead of crashing (test reproduces the old KeyError); root `SYSTEM_PROMPT.md` with rationale + exact prompt, guarded by a drift test; README walkthrough with the OCR receipt, real eval output and a follow-up. ADR-0006 proposed for the incomplete-extraction P1.
- Piece 7: ADR-0006 accepted and implemented. A ```json reply counts as complete only with `finish_reason: "stop"` and a closed block that parses with `document_type` + `fields`. Otherwise an error chunk, or a 502 when not streamed, and `outcome: incomplete_extraction`. 34 tests pass, and the repro test fails on the old code.
- Removed `SYSTEM_PROMPT.md` and its drift test at the user's request. The prompt lives only in `middleware/app/prompts/system.md`, with its rationale in ADR-0002.
