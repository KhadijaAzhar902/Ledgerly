from datetime import date
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import JSON, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ledgerly.models.base import Base, TimestampMixin


class TransactionSource(StrEnum):
    MANUAL = "manual"
    IMPORT = "import"
    RECEIPT = "receipt"
    RECURRING = "recurring"


class Transaction(TimestampMixin, Base):
    """A money movement. Negative amounts are spending, positive amounts are income."""

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("user_id", "fingerprint", name="user_fingerprint"),
        Index("ix_transactions_user_date", "user_id", "date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), index=True
    )
    date: Mapped[date]
    amount: Mapped[Decimal]
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    description: Mapped[str] = mapped_column(String(255))
    merchant: Mapped[str] = mapped_column(String(120), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    source: Mapped[TransactionSource] = mapped_column(String(20), default=TransactionSource.MANUAL)
    fingerprint: Mapped[str] = mapped_column(String(64))
    is_anomaly: Mapped[bool] = mapped_column(default=False)
