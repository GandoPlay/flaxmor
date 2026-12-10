import argparse
import asyncio
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import httpx
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from evals.cases import Case, load_cases
from evals.scoring import CHECKS, score

ROOT = Path(__file__).resolve().parents[2]
PROMPT_FILE = ROOT / "middleware" / "app" / "prompts" / "system.md"
RESULTS = Path(__file__).parent / "results"


class EvalSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    middleware_api_key: SecretStr
    middleware_url: str = "http://localhost:8000"
    upstream_model: str = "unknown"


async def ask(client: httpx.AsyncClient, case: Case) -> str:
    payload = {"model": "flaxmor", "stream": True, "messages": case.chat()}
    reply = ""
    async with client.stream("POST", "/v1/chat/completions", json=payload) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if line.startswith("data: ") and line != "data: [DONE]":
                event = json.loads(line.removeprefix("data: "))
                if "error" in event:
                    return f"{reply}\n[stream failed: {event['error'].get('message')}]"
                for choice in event["choices"]:
                    reply += choice["delta"].get("content") or ""
    return reply


async def run_case(client: httpx.AsyncClient, limit: asyncio.Semaphore, case: Case, run: int) -> dict:
    async with limit:
        try:
            reply = await ask(client, case)
        except httpx.HTTPError as exc:
            reply = f"[request failed: {exc!r}]"
    checks = score(reply, case.source_text(), case.expect)
    return {"case": case.id, "run": run, "reply": reply, "checks": [asdict(check) for check in checks]}


def tally(results: list[dict]) -> dict[str, dict[str, list[int]]]:
    table: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for result in results:
        for check in result["checks"]:
            cell = table[result["case"]][check["name"]]
            cell[0] += check["ok"]
            cell[1] += 1
    return table


def render(table: dict[str, dict[str, list[int]]], case_ids: list[str]) -> str:
    totals = {name: [sum(table[c][name][i] for c in case_ids if name in table[c]) for i in (0, 1)] for name in CHECKS}
    width = max(len(c) for c in [*case_ids, "TOTAL"]) + 2
    header = "case".ljust(width) + "".join(name[:13].rjust(15) for name in CHECKS)
    lines = [header, "-" * len(header)]
    for case_id in [*case_ids, "TOTAL"]:
        row = totals if case_id == "TOTAL" else table[case_id]
        cells = [f"{row[name][0]}/{row[name][1]}" if name in row and row[name][1] else "-" for name in CHECKS]
        if case_id == "TOTAL":
            lines.append("-" * len(header))
        lines.append(case_id.ljust(width) + "".join(cell.rjust(15) for cell in cells))
    return "\n".join(lines)


def failures(results: list[dict]) -> str:
    counts = Counter(
        (result["case"], check["name"], check["detail"])
        for result in results
        for check in result["checks"]
        if not check["ok"]
    )
    return "\n".join(f"  {case}  {name}: {detail}  (x{n})" for (case, name, detail), n in sorted(counts.items()))


async def evaluate(args: argparse.Namespace) -> None:
    settings = EvalSettings()
    cases = [case for case in load_cases() if not args.case or case.id in args.case]
    prompt_hash = hashlib.sha256(PROMPT_FILE.read_bytes()).hexdigest()[:6]
    headers = {"Authorization": f"Bearer {settings.middleware_api_key.get_secret_value()}"}
    limit = asyncio.Semaphore(args.concurrency)

    async with httpx.AsyncClient(base_url=settings.middleware_url, headers=headers, timeout=180) as client:
        results = await asyncio.gather(
            *(run_case(client, limit, case, run) for case in cases for run in range(args.runs))
        )

    table = tally(results)
    case_ids = [case.id for case in cases]
    print(f"prompt {prompt_hash}  model {settings.upstream_model}  {len(cases)} cases x {args.runs} runs\n")
    print(render(table, case_ids))
    print("\nfailures:\n" + (failures(results) or "  none"))

    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}-{prompt_hash}-{settings.upstream_model}.json"
    report = {
        "prompt_hash": prompt_hash,
        "model": settings.upstream_model,
        "runs": args.runs,
        "summary": {case_id: dict(table[case_id]) for case_id in case_ids},
        "results": results,
    }
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"\nsaved {path.relative_to(ROOT)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the extraction evals against the live middleware (ADR-0003).")
    parser.add_argument("--runs", type=int, default=3, help="times to run each case (default 3)")
    parser.add_argument("--case", action="append", help="only run this case id; repeatable")
    parser.add_argument("--concurrency", type=int, default=6, help="requests in flight (default 6)")
    asyncio.run(evaluate(parser.parse_args()))


if __name__ == "__main__":
    main()
