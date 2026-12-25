from datetime import datetime

from sqlalchemy import DateTime, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class HandledRequest(Base):
    """A change that came with a ``request_id``, and what it was answered with.

    Written in the transaction of the change itself, so the same id from the
    same caller is never carried out twice, also after a restart. Kept for two
    days. Of the answer only ids and how each thing ended: never a name or a
    text. Read and written only through services/asked.py.
    """

    __tablename__ = "handled_requests"

    # "token:<user id>" or "session:<user id>": a person is the same person with every token
    caller: Mapped[str] = mapped_column(Text, primary_key=True)
    request_id: Mapped[str] = mapped_column(Text, primary_key=True)
    tool: Mapped[str] = mapped_column(Text, nullable=False)
    # Of the call's own arguments: the same id with others is a conflict
    fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[int] = mapped_column(Integer, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
