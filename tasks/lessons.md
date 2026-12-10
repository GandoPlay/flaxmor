# Lessons

## Explaining designs to the user

- **Pattern:** I explained ADR-0002 as one long message with every decision, alternatives tables and side findings. The user had asked for one piece at a time.
- **Rule:** Explain one decision per message, in plain words, with one concrete example. Stop and wait for **next**. Put alternatives and evidence in the ADR file, not in chat, unless the user asks.

## Stay on the written spec

- **Pattern:** ADR-0002 replaced the conversation with only the latest message and planned separate prompts per mode. The spec says to prepend one system prompt to the messages and stream the response back.
- **Rule:** Before proposing a design, check it line by line against the user's spec. Call out any deviation as a deviation, with the reason, and let the user decide. Don't slip it in as a design detail.

## Read the provider's docs before deciding on an API feature

- **Pattern:** I decided against OpenAI Structured Outputs from memory and prototype runs, without reading OpenAI's guide. The user asked whether the decision was based on it.
- **Rule:** Before any ADR decision about a provider feature, read the provider's current docs page, link it in the ADR, and say what it recommends, even if the ADR goes another way.

## Reuse before building

- **Pattern:** I proposed a hand-written streaming JSON indenter. The user pointed to the stdlib `json` module.
- **Rule:** Before writing a helper, check the stdlib and the libraries already in use. If they can't do it as-is, change the approach (here, the model indents and `json` checks the result) before writing custom code.

## Live API calls cost the user money

- **Pattern:** I ran many eval rounds and model comparisons on the user's OpenAI key without asking each time.
- **Rule:** Calls that spend the API key (evals, prototypes, live chats) only run when the user asks. Otherwise verify offline with mocked tests and source reading, and say what a live run would add.

## Basic version first

- **Pattern:** For operability I designed a 6-row error table, a new timeout setting, new files and an extra test. The user said "don't over engineer it, just make the basic work" and "keep the routes simple".
- **Rule:** Propose the smallest version that meets the stated requirement. A richer option goes in the ADR as one line, not in the plan and not as an "I'd also add".
