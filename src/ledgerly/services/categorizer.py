"""Assign categories to transactions: user rules first, then built-in keywords, then Claude."""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.ai import client as ai
from ledgerly.ai.prompts import CATEGORIZE_SCHEMA, CATEGORIZE_SYSTEM
from ledgerly.models import Category, CategoryKind, CategoryRule, Transaction

log = logging.getLogger(__name__)

# name -> (kind, color, keywords)
DEFAULT_CATEGORIES: dict[str, tuple[CategoryKind, str, tuple[str, ...]]] = {
    "Groceries": (
        CategoryKind.EXPENSE,
        "#16a34a",
        (
            "grocery",
            "supermarket",
            "aldi",
            "lidl",
            "tesco",
            "walmart",
            "kroger",
            "whole foods",
            "trader joe",
            "costco",
        ),
    ),
    "Dining": (
        CategoryKind.EXPENSE,
        "#ea580c",
        (
            "restaurant",
            "cafe",
            "coffee",
            "starbucks",
            "mcdonald",
            "pizza",
            "chipotle",
            "burger",
            "uber eats",
            "doordash",
            "deliveroo",
        ),
    ),
    "Transport": (
        CategoryKind.EXPENSE,
        "#2563eb",
        ("uber", "lyft", "taxi", "metro", "transit", "fuel", "shell", "chevron", "parking", "train"),
    ),
    "Utilities": (
        CategoryKind.EXPENSE,
        "#0891b2",
        ("electric", "water bill", "gas bill", "internet", "broadband", "phone bill", "verizon", "comcast"),
    ),
    "Rent": (CategoryKind.EXPENSE, "#7c3aed", ("rent", "landlord", "mortgage")),
    "Subscriptions": (
        CategoryKind.EXPENSE,
        "#db2777",
        ("netflix", "spotify", "prime", "disney", "youtube premium", "icloud", "subscription"),
    ),
    "Shopping": (
        CategoryKind.EXPENSE,
        "#ca8a04",
        ("amazon", "ebay", "ikea", "zara", "h&m", "target", "best buy"),
    ),
    "Health": (
        CategoryKind.EXPENSE,
        "#dc2626",
        ("pharmacy", "doctor", "dental", "clinic", "hospital", "gym", "fitness"),
    ),
    "Entertainment": (
        CategoryKind.EXPENSE,
        "#9333ea",
        ("cinema", "theatre", "concert", "steam", "playstation", "xbox", "ticket"),
    ),
    "Travel": (
        CategoryKind.EXPENSE,
        "#0d9488",
        ("airline", "airbnb", "hotel", "booking.com", "expedia", "ryanair", "flight"),
    ),
    "Salary": (CategoryKind.INCOME, "#15803d", ("salary", "payroll", "wages")),
    "Other income": (CategoryKind.INCOME, "#4d7c0f", ("refund", "interest", "dividend", "cashback")),
    "Transfers": (CategoryKind.TRANSFER, "#475569", ("transfer", "savings deposit")),
}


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


async def seed_default_categories(session: AsyncSession, user_id: int) -> None:
    for name, (kind, color, keywords) in DEFAULT_CATEGORIES.items():
        category = Category(user_id=user_id, name=name, kind=kind, color=color)
        session.add(category)
        await session.flush()
        for word in keywords:
            # Built-in keywords get negative priority so a user's own rules always win.
            session.add(CategoryRule(user_id=user_id, category_id=category.id, pattern=word, priority=-1))


async def load_rules(session: AsyncSession, user_id: int) -> list[Rule]:
    rows = await session.scalars(select(CategoryRule).where(CategoryRule.user_id == user_id))
    return [Rule(r.pattern, r.category_id, r.priority) for r in rows]


async def categorize(
    session: AsyncSession, user_id: int, transactions: Sequence[Transaction], use_ai: bool = True
) -> int:
    """Fill in category_id where it is missing. Returns how many were categorized."""
    rules = await load_rules(session, user_id)
    done = 0
    leftover: list[Transaction] = []
    for tx in transactions:
        if tx.category_id is not None:
            continue
        category_id = match_rule(f"{tx.description} {tx.merchant}", rules)
        if category_id is None:
            leftover.append(tx)
        else:
            tx.category_id = category_id
            done += 1
    if leftover and use_ai and ai.ai_enabled():
        done += await _categorize_with_ai(session, user_id, leftover)
    return done


async def _categorize_with_ai(
    session: AsyncSession, user_id: int, transactions: Sequence[Transaction]
) -> int:
    categories = list(await session.scalars(select(Category).where(Category.user_id == user_id)))
    by_name = {c.name.lower(): c.id for c in categories}
    done = 0
    for start in range(0, len(transactions), 100):
        chunk = transactions[start : start + 100]
        lines = "\n".join(f"{tx.id}\t{tx.description}\t{tx.amount}" for tx in chunk)
        prompt = (
            f"Categories: {', '.join(c.name for c in categories)}\n\n"
            f"Transactions (id, description, amount):\n{lines}"
        )
        try:
            data = await ai.structured(
                system=CATEGORIZE_SYSTEM,
                content=[{"type": "text", "text": prompt}],
                schema=CATEGORIZE_SCHEMA,
            )
        except ai.AIUnavailable as exc:
            log.info("AI categorization skipped: %s", exc)
            return done
        picks = {item["id"]: item["category"] for item in data.get("results", [])}
        for tx in chunk:
            name = picks.get(tx.id)
            if name and name.lower() in by_name:
                tx.category_id = by_name[name.lower()]
                done += 1
    return done
