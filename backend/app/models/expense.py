from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Expense(Base):
    """Something one person paid for, or (kind "settlement") a payback between two."""

    __tablename__ = "expenses"
    __table_args__ = (Index("ix_expenses_household_day", "household_id", "day"),)

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False, default="expense")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    # Money is whole cents, never floats
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    paid_by: Mapped[str] = mapped_column(Text, ForeignKey("users.id"), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    created_by: Mapped[str] = mapped_column(Text, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    shares: Mapped[list["ExpenseShare"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="ExpenseShare.user_id",
    )


class ExpenseShare(Base):
    """How much of an expense one person owes. Shares add up to the amount."""

    __tablename__ = "expense_shares"

    expense_id: Mapped[str] = mapped_column(Text, ForeignKey("expenses.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, ForeignKey("users.id"), primary_key=True)
    share_cents: Mapped[int] = mapped_column(Integer, nullable=False)
