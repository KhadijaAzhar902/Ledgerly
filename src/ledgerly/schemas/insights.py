"""Schemas for reports and insights."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class CategoryTotal(BaseModel):
    category_id: int | None
    category: str
    total: Decimal


class MonthlySummary(BaseModel):
    month: date
    income: Decimal
    expenses: Decimal
    net: Decimal
    savings_rate: float
    by_category: list[CategoryTotal]


class CashflowPoint(BaseModel):
    month: date
    income: Decimal
    expenses: Decimal
    net: Decimal
