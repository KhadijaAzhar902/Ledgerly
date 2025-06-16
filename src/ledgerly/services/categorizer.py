"""Assign categories to transactions with keyword rules."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.models import CategoryRule, Transaction


@dataclass(frozen=True)
class Rule:
    pattern: str
    category_id: int
    priority: int = 0


def match_rule(description: str, rules: Sequence[Rule]) -> int | None:
    """Return the category of the best matching rule: highest priority, then longest pattern."""
    text = description.lower()
    # A pattern must start at a word boundary, so "rent" matches "RENT MAY" but not "current".
    hits = [r for r in rules if re.search(rf"(?<![a-z0-9]){re.escape(r.pattern.lower())}", text)]
    if not hits:
        return None
    best = max(hits, key=lambda r: (r.priority, len(r.pattern)))
    return best.category_id


async def load_rules(session: AsyncSession, user_id: int) -> list[Rule]:
    rows = await session.scalars(select(CategoryRule).where(CategoryRule.user_id == user_id))
    return [Rule(r.pattern, r.category_id, r.priority) for r in rows]


async def categorize(session: AsyncSession, user_id: int, transactions: Sequence[Transaction]) -> int:
    """Fill in category_id where it is missing. Returns how many were categorized."""
    rules = await load_rules(session, user_id)
    done = 0
    for tx in transactions:
        if tx.category_id is not None:
            continue
        category_id = match_rule(f"{tx.description} {tx.merchant}", rules)
        if category_id is not None:
            tx.category_id = category_id
            done += 1
    return done
