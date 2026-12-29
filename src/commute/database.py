from datetime import date, datetime, time

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from commute.config import Settings


class Base(DeclarativeBase):
    pass


class Commuter(Base):
    __tablename__ = "commuter"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    timezone: Mapped[str | None] = mapped_column(String(100))
    step: Mapped[str] = mapped_column(String(32), default="home")
    editing: Mapped[bool] = mapped_column(default=False)
    pending: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    last_message: Mapped[int] = mapped_column(BigInteger, default=0)
    last_office_check: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_home_check: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Location(Base):
    __tablename__ = "location"
    __table_args__ = (
        CheckConstraint("kind in ('home','office')"),
        CheckConstraint("latitude between -90 and 90"),
        CheckConstraint("longitude between -180 and 180"),
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("commuter.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(160))
    latitude: Mapped[float]
    longitude: Mapped[float]


class Preference(Base):
    __tablename__ = "commute_preference"
    __table_args__ = (CheckConstraint("buffer_minutes between 0 and 120"),)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("commuter.id", ondelete="CASCADE"), primary_key=True
    )
    morning: Mapped[time | None]
    evening: Mapped[time | None]
    arrival: Mapped[time | None]
    mode: Mapped[str | None] = mapped_column(String(24))
    days: Mapped[list[int] | None] = mapped_column(ARRAY(SmallInteger))
    buffer_minutes: Mapped[int] = mapped_column(default=10)
    enabled: Mapped[bool] = mapped_column(default=True)
    morning_lead: Mapped[int] = mapped_column(server_default="30")
    evening_lead: Mapped[int] = mapped_column(server_default="30")
    holiday_policy: Mapped[str] = mapped_column(String(16), server_default="national")


class Notification(Base):
    __tablename__ = "notification"
    __table_args__ = (
        UniqueConstraint("user_id", "day", "direction", "kind", name="uq_notification_occurrence"),
        Index("ix_notification_due", "status", "scheduled_for"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("commuter.id", ondelete="CASCADE"))
    day: Mapped[date]
    direction: Mapped[str] = mapped_column(String(8))
    kind: Mapped[str] = mapped_column(String(12))
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    departure: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WebhookReceipt(Base):
    __tablename__ = "webhook_receipt"
    update_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    received: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Approved(Base):
    __tablename__ = "approved"
    telegram_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)


class Attempt(Base):
    __tablename__ = "api_attempt"
    __table_args__ = (Index("ix_attempt_operation_time", "operation", "started"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    operation: Mapped[str] = mapped_column(String(80))
    started: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    outcome: Mapped[str] = mapped_column(String(12))
    latency_ms: Mapped[int | None]
    user_id: Mapped[int | None] = mapped_column(ForeignKey("commuter.id", ondelete="SET NULL"))
    sku: Mapped[str | None] = mapped_column(String(16))


def database(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.url(asynchronous=True), pool_pre_ping=True, hide_parameters=True
    )
