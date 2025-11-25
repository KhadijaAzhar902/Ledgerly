"""Check the real Claude integration end to end. Makes three small, low-effort API calls.

    ant auth login          # or set ANTHROPIC_API_KEY
    python scripts/verify_ai.py

Prints, for each feature, whether Claude answered and what it returned. Then it simulates an
outage of the main model (a 529 "overloaded" reply) and checks that the fallback model answers.
"""

import asyncio
import os
import sys
from datetime import date
from types import SimpleNamespace
from typing import Any

os.environ["LEDGERLY_AI_ENABLED"] = "true"

import anthropic
import httpx

from ledgerly.ai import client as ai
from ledgerly.ai.prompts import CATEGORIZE_SCHEMA, CATEGORIZE_SYSTEM, RECEIPT_SCHEMA, RECEIPT_SYSTEM
from ledgerly.config import get_settings
from ledgerly.services.nl_query import parse_with_ai

RECEIPT = "CORNER BAKERY\n2027-05-14\nCroissant 3.20\nLatte 4.10\nTax 0.58\nTOTAL 7.88\n"


async def check(name: str, coro: Any) -> bool:
    try:
        result = await coro
    except ai.AIUnavailable as exc:
        print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
        return False
    print(f"[ OK ] {name}: {result}")
    return True


async def main() -> int:
    settings = get_settings()
    print(f"main model {settings.ai_model}, fallback {settings.ai_fallback_model}\n")
    results = [
        await check(
            "categorize",
            ai.structured(
                system=CATEGORIZE_SYSTEM,
                content=[
                    {
                        "type": "text",
                        "text": "Categories: Groceries, Dining, Health\n\n"
                        "Transactions (id, description, amount):\n1\tTESCO STORES 3321\t-54.10\n"
                        "2\tDR SMITH DENTAL\t-120.00",
                    }
                ],
                schema=CATEGORIZE_SCHEMA,
            ),
        ),
        await check(
            "receipt",
            ai.structured(
                system=RECEIPT_SYSTEM,
                content=[
                    {"type": "text", "text": f"Receipt text:\n{RECEIPT}"},
                    {"type": "text", "text": "Extract this receipt."},
                ],
                schema=RECEIPT_SCHEMA,
            ),
        ),
        await check(
            "question",
            parse_with_ai(
                "How much did I spend on dining last month?", date.today(), ["Dining", "Groceries"]
            ),
        ),
    ]

    # Simulated outage: the main model answers 529 (overloaded), so the fallback must answer.
    real_client = ai._get_client()
    calls: list[str] = []

    async def flaky_create(**kwargs: Any) -> Any:
        calls.append(kwargs["model"])
        if kwargs["model"] == settings.ai_model:
            request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
            raise anthropic.InternalServerError(
                "overloaded", response=httpx.Response(529, request=request), body=None
            )
        return await real_client.messages.create(**kwargs)

    ai._client = SimpleNamespace(messages=SimpleNamespace(create=flaky_create))  # type: ignore[assignment]
    ok = await check(
        "fallback after 529",
        ai.structured(
            system="Reply with the JSON asked for.",
            content=[{"type": "text", "text": 'Return {"answer": "pong"}.'}],
            schema={
                "type": "object",
                "properties": {"answer": {"type": "string"}},
                "required": ["answer"],
                "additionalProperties": False,
            },
        ),
    )
    print(f"       models tried: {calls}")
    results.append(ok and calls == [settings.ai_model, settings.ai_fallback_model])
    ai._client = real_client

    print("\nall checks passed" if all(results) else "\nsome checks failed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
