"""Thin wrapper around the Claude API that returns schema-validated JSON.

Every AI feature has a non-AI fallback, so callers catch `AIUnavailable` and carry on.
"""

import json
import logging
from typing import Any, cast

import anthropic
from anthropic.types import MessageParam, OutputConfigParam

from ledgerly.config import get_settings

log = logging.getLogger(__name__)

_client: anthropic.AsyncAnthropic | None = None


class AIUnavailable(Exception):
    """AI is switched off, misconfigured, refused, or the call failed."""


def ai_enabled() -> bool:
    return get_settings().ai_enabled


def _get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        # Credentials come from ANTHROPIC_API_KEY or an `ant auth login` profile.
        settings = get_settings()
        _client = anthropic.AsyncAnthropic(timeout=settings.ai_timeout_seconds, max_retries=2)
    return _client


async def structured(
    *,
    system: str,
    content: list[dict[str, Any]],
    schema: dict[str, Any],
    effort: str = "low",
    max_tokens: int = 4096,
) -> dict[str, Any]:
    """Ask Claude for JSON matching `schema` and return it parsed."""
    if not ai_enabled():
        raise AIUnavailable("AI features are disabled")
    model = get_settings().ai_model
    try:
        response = await _get_client().messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            output_config=cast(
                OutputConfigParam, {"effort": effort, "format": {"type": "json_schema", "schema": schema}}
            ),
            messages=cast(list[MessageParam], [{"role": "user", "content": content}]),
        )
    except anthropic.APIStatusError as exc:
        log.warning("Claude %s returned %s (request %s)", model, exc.status_code, exc.request_id)
        raise AIUnavailable(f"Claude API error {exc.status_code}") from exc
    except anthropic.AnthropicError as exc:
        raise AIUnavailable(str(exc)) from exc

    if response.stop_reason == "refusal":
        log.info("Claude %s declined the request", model)
        raise AIUnavailable("the request was declined")
    if response.stop_reason == "max_tokens":
        raise AIUnavailable("the response was cut off")
    text = next((block.text for block in response.content if block.type == "text"), None)
    if text is None:
        raise AIUnavailable("no text in the response")
    try:
        data: dict[str, Any] = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AIUnavailable("the response was not valid JSON") from exc
    return data
