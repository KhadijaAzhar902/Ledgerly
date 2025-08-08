"""Schemas for reports and insights."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from ledgerly.models import ReceiptStatus
from ledgerly.schemas.common import ORMModel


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


class ReceiptOut(ORMModel):
    id: int
    account_id: int
    transaction_id: int | None
    filename: str
    status: ReceiptStatus
    merchant: str | None
    total: Decimal | None
    receipt_date: date | None
    extracted: dict[str, Any]
    error: str
    created_at: datetime
