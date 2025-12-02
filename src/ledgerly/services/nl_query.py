"""Answer plain-English questions about your money.

The question becomes a `QuerySpec` (by Claude when AI is on, otherwise by a rule-based parser),
and the spec runs as an ordinary SQLAlchemy query. The model never writes SQL.
"""

import calendar
import logging
import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ledgerly.ai import client as ai
from ledgerly.ai.prompts import QUERY_SCHEMA, QUERY_SYSTEM
from ledgerly.models import Category, Transaction
from ledgerly.schemas.insights import ChatResponse
from ledgerly.services.currency import user_converter
from ledgerly.services.dates import add_months, last_n_days, month_range, month_start
from ledgerly.services.reports import spending_by_category, top_merchants

log = logging.getLogger(__name__)

DECLINED = "Sorry, I can't help with that question. Try asking about your spending, income or merchants."

Metric = Literal["spent", "income", "count", "average", "top_merchants", "by_category"]
MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
MONTHS.update({name.lower(): i for i, name in enumerate(calendar.month_abbr) if name})


class QuerySpec(BaseModel):
    metric: Metric = "spent"
    category: str | None = None
    merchant: str | None = None
    start: date
    end: date


def _period(text: str, today: date) -> tuple[date, date]:
    if "last month" in text:
        return month_range(add_months(month_start(today), -1))
    if "this year" in text:
        return date(today.year, 1, 1), today
    if "last year" in text:
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if "this week" in text:
        return today - timedelta(days=today.weekday()), today
    if "today" in text:
        return today, today
    if "yesterday" in text:
        y = today - timedelta(days=1)
        return y, y
    days = re.search(r"last (\d{1,3}) days", text)
    if days:
        return last_n_days(today, int(days.group(1)))
    year_match = re.search(r"\b(20\d{2})\b", text)
    word = next((w for w in re.findall(r"[a-z]+", text) if w in MONTHS and w != "may"), None)
    # "may" is also an English verb; only treat it as a month next to "in"/"of"/a year.
    if word is None and re.search(r"\b(in|of|during) may\b|\bmay (20\d{2})\b", text):
        word = "may"
    if word:
        month = MONTHS[word]
        year = int(year_match.group(1)) if year_match else today.year
        if not year_match and month > today.month:
            year -= 1
        return month_range(date(year, month, 1))
    if year_match:
        year = int(year_match.group(1))
        return date(year, 1, 1), date(year, 12, 31)
    return month_start(today), today


def parse_question(question: str, today: date, categories: list[str]) -> QuerySpec:
    """Rule-based parser used when AI is off or unavailable."""
    text = question.lower()
    metric: Metric = "spent"
    if re.search(r"\b(earn|earned|income|salary|received|made)\b", text):
        metric = "income"
    elif re.search(r"\bhow many\b|\bcount\b|\bnumber of\b", text):
        metric = "count"
    elif re.search(r"\baverage\b|\bavg\b|\btypical\b", text):
        metric = "average"
    elif re.search(r"\b(top|biggest|most) (merchant|shop|store|place)s?\b|\bwhere\b", text):
        metric = "top_merchants"
    elif re.search(r"\bby category\b|\bbreakdown\b|\bper category\b", text):
        metric = "by_category"

    category = next(
        (
            c
            for c in sorted(categories, key=len, reverse=True)
            if re.search(rf"\b{re.escape(c.lower())}\b", text)
        ),
        None,
    )
    merchant = None
    at = re.search(r"\b(?:at|on|from) ([a-z0-9&' ]+?)(?: in | last | this | during |\?|$)", text)
    if at and category is None:
        candidate = at.group(1).strip()
        if candidate and candidate.split()[0] not in MONTHS and not candidate.startswith(("last", "this")):
            merchant = candidate
    start, end = _period(text, today)
    return QuerySpec(metric=metric, category=category, merchant=merchant, start=start, end=end)


async def parse_with_ai(question: str, today: date, categories: list[str]) -> QuerySpec:
    prompt = (
        f"Today is {today.isoformat()} ({today.strftime('%A')}).\n"
        f"Categories: {', '.join(categories) or 'none'}\n\nQuestion: {question}"
    )
    data = await ai.structured(
        system=QUERY_SYSTEM, content=[{"type": "text", "text": prompt}], schema=QUERY_SCHEMA
    )
    return QuerySpec.model_validate(data)


def _money(value: Decimal) -> str:
    return f"{value:,.2f}"


async def run(
    session: AsyncSession, user_id: int, spec: QuerySpec
) -> tuple[str, Decimal | None, list[dict[str, object]]]:
    period = f"between {spec.start:%d %b %Y} and {spec.end:%d %b %Y}"
    if spec.metric == "top_merchants":
        rows = await top_merchants(session, user_id, spec.start, spec.end, limit=5)
        if not rows:
            return f"You have no spending {period}.", None, []
        names = ", ".join(f"{r['merchant']} ({r['total']})" for r in rows)
        return f"Your top merchants {period}: {names}.", None, rows
    if spec.metric == "by_category":
        totals = await spending_by_category(session, user_id, spec.start, spec.end)
        rows = [t.model_dump(mode="json") for t in totals]
        if not totals:
            return f"You have no spending {period}.", None, []
        parts = ", ".join(f"{t.category} {_money(t.total)}" for t in totals[:6])
        return f"Spending by category {period}: {parts}.", None, rows

    conditions = [Transaction.user_id == user_id, Transaction.date.between(spec.start, spec.end)]
    conditions.append(Transaction.amount > 0 if spec.metric == "income" else Transaction.amount < 0)
    label = "everything"
    if spec.category:
        category_id = await session.scalar(
            select(Category.id).where(
                Category.user_id == user_id, func.lower(Category.name) == spec.category.lower()
            )
        )
        if category_id is None:
            return f"You don't have a category called {spec.category}.", None, []
        conditions.append(Transaction.category_id == category_id)
        label = spec.category
    if spec.merchant:
        pattern = f"%{spec.merchant.lower()}%"
        conditions.append(
            func.lower(Transaction.merchant).like(pattern) | func.lower(Transaction.description).like(pattern)
        )
        label = spec.merchant.title()

    to_base = await user_converter(session, user_id)
    groups = await session.execute(
        select(Transaction.currency, func.sum(Transaction.amount), func.count())
        .where(*conditions)
        .group_by(Transaction.currency)
    )
    total, count = Decimal("0"), 0
    for currency, subtotal, n in groups.all():
        total += to_base(Decimal(subtotal), currency)
        count += n
    total = abs(total).quantize(Decimal("0.01"))
    if spec.metric == "count":
        return f"You made {count} payments on {label} {period}.", Decimal(count), []
    if spec.metric == "average":
        avg = (total / count).quantize(Decimal("0.01")) if count else Decimal("0")
        return f"Your average payment on {label} {period} was {_money(avg)} ({count} payments).", avg, []
    if spec.metric == "income":
        return f"You received {_money(total)} {period}.", total, []
    return f"You spent {_money(total)} on {label} {period} ({count} transactions).", total, []


async def answer(
    session: AsyncSession, user_id: int, question: str, today: date | None = None
) -> ChatResponse:
    today = today or date.today()
    categories = list(await session.scalars(select(Category.name).where(Category.user_id == user_id)))
    used_ai = False
    spec: QuerySpec | None = None
    if ai.ai_enabled():
        try:
            spec = await parse_with_ai(question, today, categories)
            used_ai = True
        except ai.AIRefused:
            # A refusal is final: answer that it was declined instead of working around it.
            return ChatResponse(answer=DECLINED, query={}, used_ai=True)
        except (ai.AIUnavailable, ValueError) as exc:
            log.info("falling back to rule-based parser: %s", exc)
    if spec is None:
        spec = parse_question(question, today, categories)
    text, value, rows = await run(session, user_id, spec)
    return ChatResponse(
        answer=text, query=spec.model_dump(mode="json"), value=value, rows=rows, used_ai=used_ai
    )
