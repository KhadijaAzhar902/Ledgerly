"""Request and response schemas for the finance API."""

from decimal import Decimal

from pydantic import BaseModel, Field

from ledgerly.models import AccountType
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
