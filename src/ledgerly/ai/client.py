"""Thin wrapper around the Claude API that returns schema-validated JSON.

Failure policy
--------------
* Technical failures (network errors, timeouts, rate limits, overloaded or 5xx responses) are
  retried by the SDK, and if the primary model still fails, the same request is sent once to
  `ai_fallback_model`.
* A safety refusal (`stop_reason == "refusal"`) is final. It is never re-sent to another model.
  Callers get `AIRefused` and use Ledgerly's own non-AI logic instead.
* Request errors (bad credentials, invalid request) are not retried on another model either,
  because the same request would fail the same way.

Every AI feature has a non-AI fallback, so callers catch `AIUnavailable` and carry on.
"""

import json
import logging
from typing import Any, cast

import anthropic
from anthropic.types import MessageParam, OutputConfigParam

from ledgerly.config import get_settings

log = logging.getLogger(__name__)

# Status codes that mean "try again later", not "this request is wrong".
TRANSIENT_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}

_client: anthropic.AsyncAnthropic | None = None


class AIUnavailable(Exception):
    """AI is switched off, misconfigured, refused, or the call failed."""


class AIRefused(AIUnavailable):
    """The model declined the request. Not retried on another model."""


class _Transient(Exception):
    """Internal: the call failed for a technical reason and may succeed on another model."""


def ai_enabled() -> bool:
    return get_settings().ai_enabled


def _get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        # Credentials come from ANTHROPIC_API_KEY or an `ant auth login` profile.
        settings = get_settings()
        _client = anthropic.AsyncAnthropic(timeout=settings.ai_timeout_seconds, max_retries=2)
    return _client


def is_transient(exc: Exception) -> bool:
    if isinstance(exc, anthropic.APIConnectionError):  # includes timeouts
        return True
    return isinstance(exc, anthropic.APIStatusError) and exc.status_code in TRANSIENT_STATUS


async def _call(
    model: str,
    system: str,
    content: list[dict[str, Any]],
    schema: dict[str, Any],
    effort: str,
    max_tokens: int,
) -> dict[str, Any]:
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
        if is_transient(exc):
            raise _Transient(f"Claude API error {exc.status_code}") from exc
        if isinstance(exc, anthropic.AuthenticationError):
            raise AIUnavailable("Claude credentials are missing or invalid") from exc
        raise AIUnavailable(f"Claude API error {exc.status_code}") from exc
    except anthropic.APIConnectionError as exc:
        raise _Transient("could not reach the Claude API") from exc
    except anthropic.AnthropicError as exc:
        raise AIUnavailable(str(exc)) from exc
    except TypeError as exc:
        # The SDK raises TypeError when no API key, token or `ant auth login` profile is found.
        if "authentication" not in str(exc).lower():
            raise
        raise AIUnavailable("no Claude credentials: run `ant auth login` or set ANTHROPIC_API_KEY") from exc

    if response.stop_reason == "refusal":
        category = getattr(response.stop_details, "category", None) if response.stop_details else None
        log.info("Claude %s declined the request (category %s)", model, category)
        raise AIRefused("the request was declined")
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
    settings = get_settings()
    models = [settings.ai_model]
    if settings.ai_fallback_model and settings.ai_fallback_model != settings.ai_model:
        models.append(settings.ai_fallback_model)

    last_error: Exception | None = None
    for model in models:
        try:
            return await _call(model, system, content, schema, effort, max_tokens)
        except _Transient as exc:
            last_error = exc
            log.warning(
                "Claude %s unavailable (%s)%s", model, exc, "; trying fallback" if model != models[-1] else ""
            )
    raise AIUnavailable(str(last_error)) from last_error
