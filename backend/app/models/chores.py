from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class TaskCompletion(Base):
    """One time a reminder was ticked off: who did it and whose turn it was."""

    __tablename__ = "task_completions"
    __table_args__ = (
        Index("ix_task_completions_household_time", "household_id", "completed_at"),
        Index("ix_task_completions_task", "task_id"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    task_id: Mapped[str] = mapped_column(Text, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str | None] = mapped_column(Text, nullable=True)       # who ticked it
    assignee: Mapped[str | None] = mapped_column(Text, nullable=True)      # whose turn it was
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
