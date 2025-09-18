"""Schemas for reports, receipts, investments and the finance assistant."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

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


class HoldingCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9.\-]+$")
    asset_type: Literal["stock", "etf", "fund", "crypto", "bond"] = "stock"
    quantity: Decimal = Field(gt=0)
    cost_basis: Decimal = Field(ge=0)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")


class HoldingOut(ORMModel):
    id: int
    symbol: str
    asset_type: str
    quantity: Decimal
    cost_basis: Decimal
    currency: str


class HoldingValuation(HoldingOut):
    price: Decimal | None
    market_value: Decimal | None
    gain: Decimal | None
    gain_percent: float | None


class PortfolioSummary(BaseModel):
    holdings: list[HoldingValuation]
    total_cost: Decimal
    total_value: Decimal
    total_gain: Decimal


class PriceUpdate(BaseModel):
    symbol: str
    price: Decimal = Field(gt=0)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")


class RateUpdate(BaseModel):
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    per_usd: Decimal = Field(gt=0)


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class ChatResponse(BaseModel):
    answer: str
    query: dict[str, Any]
    value: Decimal | None = None
    rows: list[dict[str, Any]] = Field(default_factory=list)
    used_ai: bool


class AnomalyOut(BaseModel):
    transaction_id: int
    date: date
    description: str
    amount: Decimal
    category: str
    score: float
