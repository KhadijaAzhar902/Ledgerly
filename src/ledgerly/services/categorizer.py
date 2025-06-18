"""Assign categories to transactions: user rules first, then built-in keywords."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.models import Category, CategoryKind, CategoryRule, Transaction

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
