"""AI code paths, with the Claude call replaced by a fake so tests stay offline and free."""

import pytest

from ledgerly.ai import client as ai


async def test_structured_reports_disabled() -> None:
    with pytest.raises(ai.AIUnavailable):
        await ai.structured(system="x", content=[{"type": "text", "text": "y"}], schema={})
