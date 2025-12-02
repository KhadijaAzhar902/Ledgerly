"""The Claude client's failure policy, tested against a scripted fake SDK client."""

from types import SimpleNamespace
from typing import Any

import anthropic
import httpx
import pytest

from ledgerly.ai import client as ai

SCHEMA = {"type": "object"}
REQUEST = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def status_error(cls: type[anthropic.APIStatusError], code: int) -> anthropic.APIStatusError:
    return cls("boom", response=httpx.Response(code, request=REQUEST), body=None)


def reply(text: str = '{"ok": true}', stop_reason: str = "end_turn") -> Any:
    return SimpleNamespace(
        stop_reason=stop_reason,
        stop_details=SimpleNamespace(category="cyber") if stop_reason == "refusal" else None,
        content=[SimpleNamespace(type="text", text=text)],
    )


@pytest.fixture
def scripted(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """script[model] is a reply or an exception; calls records which models were tried."""
    state: dict[str, Any] = {"script": {}, "calls": []}

    async def create(**kwargs: Any) -> Any:
        state["calls"].append(kwargs["model"])
        outcome = state["script"][kwargs["model"]]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(ai, "ai_enabled", lambda: True)
    monkeypatch.setattr(ai, "_get_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=create)))
    return state


async def ask() -> dict[str, Any]:
    return await ai.structured(system="s", content=[{"type": "text", "text": "q"}], schema=SCHEMA)


async def test_success_uses_primary_model_only(scripted: dict[str, Any]) -> None:
    scripted["script"]["claude-opus-5-5"] = reply()
    assert await ask() == {"ok": True}
    assert scripted["calls"] == ["claude-opus-5-5"]


@pytest.mark.parametrize(
    "error",
    [
        status_error(anthropic.InternalServerError, 529),
        status_error(anthropic.InternalServerError, 503),
        status_error(anthropic.RateLimitError, 429),
        anthropic.APIConnectionError(request=REQUEST),
        anthropic.APITimeoutError(request=REQUEST),
    ],
)
async def test_technical_failure_falls_back(scripted: dict[str, Any], error: Exception) -> None:
    scripted["script"] = {"claude-opus-5-5": error, "claude-sonnet-5-5": reply('{"from": "fallback"}')}
    assert await ask() == {"from": "fallback"}
    assert scripted["calls"] == ["claude-opus-5-5", "claude-sonnet-5-5"]


async def test_refusal_is_final(scripted: dict[str, Any]) -> None:
    scripted["script"] = {"claude-opus-5-5": reply(stop_reason="refusal"), "claude-sonnet-5-5": reply()}
    with pytest.raises(ai.AIRefused):
        await ask()
    assert scripted["calls"] == ["claude-opus-5-5"]


async def test_refusal_on_fallback_is_final_too(scripted: dict[str, Any]) -> None:
    scripted["script"] = {
        "claude-opus-5-5": status_error(anthropic.InternalServerError, 529),
        "claude-sonnet-5-5": reply(stop_reason="refusal"),
    }
    with pytest.raises(ai.AIRefused):
        await ask()


@pytest.mark.parametrize(
    "error",
    [status_error(anthropic.AuthenticationError, 401), status_error(anthropic.BadRequestError, 400)],
)
async def test_request_errors_do_not_fall_back(scripted: dict[str, Any], error: Exception) -> None:
    scripted["script"] = {"claude-opus-5-5": error, "claude-sonnet-5-5": reply()}
    with pytest.raises(ai.AIUnavailable):
        await ask()
    assert scripted["calls"] == ["claude-opus-5-5"]


async def test_both_models_down(scripted: dict[str, Any]) -> None:
    down = status_error(anthropic.InternalServerError, 500)
    scripted["script"] = {"claude-opus-5-5": down, "claude-sonnet-5-5": down}
    with pytest.raises(ai.AIUnavailable):
        await ask()
    assert len(scripted["calls"]) == 2


@pytest.mark.parametrize(("text", "stop"), [("not json", "end_turn"), ('{"cut": ', "max_tokens")])
async def test_bad_output_is_unavailable(scripted: dict[str, Any], text: str, stop: str) -> None:
    scripted["script"]["claude-opus-5-5"] = reply(text, stop)
    with pytest.raises(ai.AIUnavailable):
        await ask()
    assert scripted["calls"] == ["claude-opus-5-5"]


async def test_refused_receipt_is_failed_not_worked_around(
    scripted: dict[str, Any], client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    """A refusal leaves the receipt failed: no other model, and no pattern parsing either."""
    scripted["script"] = {"claude-opus-5-5": reply(stop_reason="refusal"), "claude-sonnet-5-5": reply()}
    files = {"file": ("r.txt", b"SHOP\nTOTAL 5.00\n", "text/plain")}
    r = await client.post("/api/v1/receipts", data={"account_id": account_id}, files=files, headers=auth)
    assert r.json()["status"] == "failed"
    assert r.json()["transaction_id"] is None
    assert scripted["calls"] == ["claude-opus-5-5"]


async def test_text_receipt_uses_patterns_when_ai_is_down(
    scripted: dict[str, Any], client: httpx.AsyncClient, auth: dict[str, str], account_id: int
) -> None:
    """When both models are down, a text receipt is still read, with the pattern parser."""
    down = status_error(anthropic.InternalServerError, 529)
    scripted["script"] = {"claude-opus-5-5": down, "claude-sonnet-5-5": down}
    files = {"file": ("r.txt", b"SHOP\n2027-05-02\nTOTAL 5.00\n", "text/plain")}
    r = await client.post("/api/v1/receipts", data={"account_id": account_id}, files=files, headers=auth)
    body = r.json()
    assert body["status"] == "processed"
    assert body["total"] == "5.00"
    # Both models were tried for the receipt (then once more by the categorizer for the new expense).
    assert scripted["calls"][:2] == ["claude-opus-5-5", "claude-sonnet-5-5"]


async def test_refused_question_is_declined(
    scripted: dict[str, Any], client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    """The assistant says it declined; it does not answer with the rule-based parser instead."""
    scripted["script"] = {"claude-opus-5-5": reply(stop_reason="refusal"), "claude-sonnet-5-5": reply()}
    r = await client.post("/api/v1/insights/chat", json={"question": "how much did I spend?"}, headers=auth)
    body = r.json()
    assert body["answer"].startswith("Sorry, I can't help")
    assert body["query"] == {}
    assert scripted["calls"] == ["claude-opus-5-5"]


async def test_question_uses_rules_when_ai_is_down(
    scripted: dict[str, Any], client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    down = status_error(anthropic.InternalServerError, 503)
    scripted["script"] = {"claude-opus-5-5": down, "claude-sonnet-5-5": down}
    r = await client.post("/api/v1/insights/chat", json={"question": "how much did I spend?"}, headers=auth)
    body = r.json()
    assert body["used_ai"] is False
    assert body["query"]["metric"] == "spent"


async def test_missing_credentials_is_unavailable(scripted: dict[str, Any]) -> None:
    """With AI on but no key or profile, the SDK raises TypeError; callers must get AIUnavailable."""
    scripted["script"]["claude-opus-5-5"] = TypeError(
        '"Could not resolve authentication method. Expected one of api_key, auth_token, or credentials"'
    )
    with pytest.raises(ai.AIUnavailable, match="credentials"):
        await ask()
    assert scripted["calls"] == ["claude-opus-5-5"]


async def test_other_type_errors_are_not_hidden(scripted: dict[str, Any]) -> None:
    scripted["script"]["claude-opus-5-5"] = TypeError("unexpected keyword argument")
    with pytest.raises(TypeError):
        await ask()
