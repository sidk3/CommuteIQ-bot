from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, String, func
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from commute.config import Settings


class Base(DeclarativeBase):
    pass


class Attempt(Base):
    __tablename__ = "api_attempt"
    __table_args__ = (Index("ix_attempt_operation_time", "operation", "started"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    operation: Mapped[str] = mapped_column(String(80))
    started: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    outcome: Mapped[str] = mapped_column(String(12))
    latency_ms: Mapped[int | None]


def database(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.url(asynchronous=True), pool_pre_ping=True, hide_parameters=True
    )
