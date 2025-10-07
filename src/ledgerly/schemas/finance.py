"""Schemas for accounts, categories, transactions, budgets and recurring payments."""

import datetime as dt
from decimal import Decimal

from pydantic import BaseModel, Field

from ledgerly.models import AccountType, CategoryKind, TransactionSource
from ledgerly.schemas.common import ORMModel

CURRENCY = Field(default="USD", pattern=r"^[A-Z]{3}$")


# ---- accounts ----
class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: AccountType = AccountType.CHECKING
    currency: str = CURRENCY
    opening_balance: Decimal = Decimal("0")


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    archived: bool | None = None


class AccountOut(ORMModel):
    id: int
    name: str
    type: AccountType
    currency: str
    opening_balance: Decimal
    archived: bool


class AccountWithBalance(AccountOut):
    balance: Decimal


# ---- categories ----
class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: CategoryKind = CategoryKind.EXPENSE
    color: str = Field(default="#64748b", pattern=r"^#[0-9a-fA-F]{6}$")
    parent_id: int | None = None


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


class CategoryOut(ORMModel):
    id: int
    name: str
    kind: CategoryKind
    color: str
    parent_id: int | None


class RuleCreate(BaseModel):
    category_id: int
    pattern: str = Field(min_length=2, max_length=100)
    priority: int = 0


class RuleOut(ORMModel):
    id: int
    category_id: int
    pattern: str
    priority: int


# ---- transactions ----
class TransactionCreate(BaseModel):
    account_id: int
    date: dt.date
    amount: Decimal = Field(max_digits=14, decimal_places=2)
    description: str = Field(min_length=1, max_length=255)
    merchant: str = Field(default="", max_length=120)
    category_id: int | None = None
    notes: str = ""
    tags: list[str] = Field(default_factory=list, max_length=20)


class TransactionUpdate(BaseModel):
    date: dt.date | None = None
    amount: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    description: str | None = Field(default=None, min_length=1, max_length=255)
    merchant: str | None = None
    category_id: int | None = None
    notes: str | None = None
    tags: list[str] | None = None


class TransactionOut(ORMModel):
    id: int
    account_id: int
    category_id: int | None
    date: dt.date
    amount: Decimal
    currency: str
    description: str
    merchant: str
    notes: str
    tags: list[str]
    source: TransactionSource
    is_anomaly: bool


class BulkCategorize(BaseModel):
    transaction_ids: list[int] = Field(min_length=1, max_length=500)
    category_id: int


class ImportResult(BaseModel):
    imported: int
    duplicates: int
    errors: list[str]


# ---- budgets ----
class BudgetCreate(BaseModel):
    category_id: int
    monthly_limit: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    rollover: bool = False


class BudgetOut(ORMModel):
    id: int
    category_id: int
    monthly_limit: Decimal
    rollover: bool


class BudgetStatus(BaseModel):
    budget_id: int
    category_id: int
    category: str
    limit: Decimal
    spent: Decimal
    remaining: Decimal
    percent: float


# ---- recurring ----
class RecurringCreate(BaseModel):
    account_id: int
    merchant: str = Field(min_length=1, max_length=120)
    amount: Decimal
    interval_days: int = Field(ge=1, le=366)
    next_due: dt.date
    category_id: int | None = None


class RecurringOut(ORMModel):
    id: int
    account_id: int
    category_id: int | None
    merchant: str
    amount: Decimal
    interval_days: int
    next_due: dt.date
    active: bool
    auto_detected: bool
