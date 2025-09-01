from datetime import date
from decimal import Decimal

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from ledgerly.models.base import Base, TimestampMixin


class RecurringPayment(TimestampMixin, Base):
    """A subscription or bill that repeats every `interval_days`."""

    __tablename__ = "recurring_payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    merchant: Mapped[str] = mapped_column(String(120))
    amount: Mapped[Decimal]
    interval_days: Mapped[int]
    next_due: Mapped[date]
    active: Mapped[bool] = mapped_column(default=True)
    auto_detected: Mapped[bool] = mapped_column(default=False)
