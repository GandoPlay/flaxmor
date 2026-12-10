# Flaxmor

Open WebUI (v0.6.5) is the chat UI. It talks only to the Flaxmor middleware, a FastAPI service that exposes an OpenAI-compatible API, adds the Flaxmor system prompt, and calls OpenAI. Open WebUI stores its data in Postgres and creates its own tables on first start.

```
Browser ─▶ Open WebUI :3000 ─▶ middleware :8000 (/v1/models, /v1/chat/completions) ─▶ OpenAI
                │
                └─▶ Postgres (volume: postgres-data)
```

## Run

```sh
cp .env.example .env   # then set OPENAI_API_KEY and the two change-me secrets
docker compose up -d --build
```

Open http://localhost:3000. The first account you sign up becomes the admin. Then follow the steps below.

## Try it in one minute

1. Open http://localhost:3000, sign in, and pick the `flaxmor` model.
2. Paste this receipt. It's `middleware/evals/documents/receipt_ocr.txt`, OCR noise included.

   ```text
      GREENLEAF MARKET #0217
     4410 Harbor Blvd  Ste B
     Tel (555) 013-7782

     12-11-2024   18:4?        Reg 3
     Cashier: MARIA

     BANANAS ORG   1.2 lb @ 0.69   0.83
     OAT MILK 64OZ               4.99
     OAT MILK 64OZ               4.99
     COUPON OATMLK              -1.00
     SOURDOUGH LOAF              6.5O
     SUBTOTAL                   16.31
     TAX 8.25%                   0.00
     T0TAL                      16.31
     VISA ****4471   AUTH 08812C
     CHANGE                      0.00

     ** RETURNS W/IN 30 DAYS W/ RECEIPT **
   ```

3. The reply streams back as one ```json block. Here are 6 of its 27 fields, taken from a real `gpt-4.1-mini` reply in the evals (`middleware/evals/results/20261210-173123-ddbfa8-gpt-4.1-mini.json`, run 0):

   ```json
   {
     "document_type": "receipt",
     "fields": [
       {
         "name": "store_name",
         "value": "GREENLEAF MARKET #0217",
         "confidence": 0.95,
         "uncertainty_reason": null
       },
       {
         "name": "date",
         "value": "12-11-2024",
         "confidence": 0.6,
         "uncertainty_reason": "12-11-2024 could be December 11 or November 12"
       },
       {
         "name": "time",
         "value": "18:4?",
         "confidence": 0.5,
         "uncertainty_reason": "Time is partially garbled"
       },
       {
         "name": "cashier",
         "value": "MARIA",
         "confidence": 0.95,
         "uncertainty_reason": null
       },
       {
         "name": "line_item_5_price",
         "value": "6.5O",
         "confidence": 0.6,
         "uncertainty_reason": "OCR noise: 'O' in '6.5O' is probably '0'"
       },
       {
         "name": "total",
         "value": "16.31",
         "confidence": 0.95,
         "uncertainty_reason": null
       }
     ]
   }
   ```

   What to check:
   - `document_type` is `receipt`.
   - The ambiguous values have confidence below 0.9 and a reason. Those are the date (day or month first), the garbled time `18:4?`, and the price `6.5O`.
   - The clear values are at 0.95 with a null reason, for example `MARIA` and `16.31`.
   - Values are copied exactly as written. `6.5O` stays `6.5O`, with no fix to `6.50`.
   - Field names can differ between runs. The same eval had `store_phone` in one run and `phone_number` in another. The values and flags are what matter.
4. Ask a follow-up: `what's the store manager's name?` The answer is plain prose with no JSON, and it says the text doesn't contain one. The real reply from the same eval run was:

   > The receipt does not contain any information about the store manager's name.

## Middleware development

```sh
cd middleware
uv sync
uv run pytest
```

- The system prompt is in `middleware/app/prompts/system.md`. Rebuild the middleware after editing it: `docker compose up -d --build middleware`.
- The OpenAI-compatible routes are in `middleware/app/routers/openai_compat.py`.
- Evals (ADR-0003) run against the live stack and cost API calls: `uv run python -m evals.run` from `middleware/`. Rebuild the middleware first if you changed the prompt.

## Operations

- `GET /health` reports that the process is up. Docker uses it as the middleware healthcheck.
- `GET /ready` reports whether OpenAI accepts the key and model. It uses a free model lookup and no tokens.
- `docker compose logs middleware` shows one JSON line per request: request id, status, `outcome`, duration. Message text is never logged.
- An OpenAI timeout (60 s) returns 504, and any other OpenAI error returns 502. A failure in the middle of a stream ends with an error chunk. See ADR-0005.
- A JSON reply that was cut off, or isn't a complete `document_type` + `fields` object, ends with "Upstream LLM error: incomplete extraction" instead of looking finished. Prose replies aren't checked. See ADR-0006.

## Notes

- Env vars configure Open WebUI until an admin saves a setting in Admin › Settings. From then on Open WebUI uses the value saved in Postgres and ignores the env var (`ENABLE_PERSISTENT_CONFIG`). After saving connection settings in the UI, change them there, or reset with `docker compose down -v`. The reset deletes all chats and users.
- Decisions and context for contributors and agents are in [`docs/adr/`](docs/adr/README.md).
- The Claude Code conversation that built this repo is in [`docs/claude-log/`](docs/claude-log/README.md).
- Automatic chat titles and tags are turned off (ADR-0004), so chats stay "New Chat". Rename them by hand.
