from datetime import datetime

from sqlalchemy import DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ServerSetting(Base):
    """One saved setting of this Nesto as a whole (not of one household).

    ``value`` is JSON; for a secret it is that JSON sealed with crypto_service.
    Read and written only through services/server_settings.py.
    """

    __tablename__ = "server_settings"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    # Empty when Nesto wrote it itself (taken over from the environment, or made at first start)
    updated_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
