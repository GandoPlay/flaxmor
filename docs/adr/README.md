# Architecture Decision Records

Read these before changing anything. Together they describe what is built and why. Read them in order. A later ADR may supersede an earlier one.

| ADR | Title | Status |
|-----|-------|--------|
| [0001](0001-baseline-architecture.md) | Baseline: Open WebUI → FastAPI middleware → OpenAI | Accepted |
| [0002](0002-extraction-system-prompt.md) | One system prompt turns GPT into a structured data extractor | Accepted |
| [0003](0003-evals.md) | Evals for the extraction prompt | Accepted |
| [0004](0004-open-webui-background-requests.md) | Turn off Open WebUI's automatic titles and tags | Accepted |
| [0005](0005-operability.md) | Health, readiness, request logs and upstream errors | Accepted |
| [0006](0006-incomplete-extraction.md) | Don't report an incomplete extraction as a success | Proposed |

Work in progress and the next planned ADRs are in [`tasks/todo.md`](../../tasks/todo.md).

## Writing an ADR

- **One decision per file.** Name it `NNNN-kebab-title.md`, numbered in sequence, and add a row to the table above.
- **Sections.** Status, Context, Decision, Consequences, Where it lives, Verification. Keep it short enough to read in two minutes.
- **Status.** `Proposed` while the decision is under review, `Accepted` once it is implemented and verified, and `Superseded by NNNN` when a later ADR replaces it.
- **Changing a decision.** Write a new ADR and mark the old one superseded. Only fix factual errors in place.
- **Facts.** Record what was verified and how, such as a command, a test or a source file at a pinned tag. Label anything unverified.
