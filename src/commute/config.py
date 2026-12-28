from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, NonNegativeInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

ROUTES = "google.computeRoutes"


class Limits(BaseModel):
    minute: NonNegativeInt = 0
    day: NonNegativeInt = 0
    month: NonNegativeInt = 0


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="COMMUTE_", extra="ignore", hide_input_in_errors=True
    )
    db_password: SecretStr = SecretStr("")
    db_host: str = Field(default="127.0.0.1", min_length=1)
    db_user: str = Field(default="commute", min_length=1)
    db_port: int = Field(default=55432, gt=0, le=65535)
    db_name: Literal["commute_dev", "commute_test"] = "commute_dev"
    offline: bool = True
    telegram_token: SecretStr = SecretStr("")
    google_routes_key: SecretStr = SecretStr("")
    admin_id: int | None = Field(default=None, gt=0, lt=2**52, repr=False)
    routes_monthly_limit: int = Field(default=400, ge=0, le=400)
    enterprise_limit: int = Field(default=800, ge=0, le=800)
    pro_limit: int = Field(default=800, ge=0, le=800)
    route_cooldown_seconds: int = Field(default=120, ge=1)
    address_book: Path = Path(".local/addresses.json")
    limits: dict[str, Limits] = Field(default_factory=dict)

    def budget(self, operation: str) -> Limits | None:
        if operation in (
            "telegram.setWebhook",
            "telegram.getWebhookInfo",
            "telegram.deleteWebhook",
        ):
            return self.limits.get(operation, Limits(minute=4, day=12, month=30))
        if operation in ("telegram.getMyCommands", "telegram.setMyCommands"):
            return self.limits.get(operation, Limits(minute=6, day=50, month=300))
        if operation == "telegram.answerCallbackQuery":
            return self.limits.get(operation, self.limits.get("telegram.sendMessage"))
        if operation != ROUTES:
            return self.limits.get(operation)
        if self.offline or not self.google_routes_key.get_secret_value().strip():
            return None
        requested = self.limits.get(ROUTES, Limits(minute=3, day=15, month=400))
        return Limits(
            minute=requested.minute,
            day=min(requested.day, 15),
            month=min(requested.month, self.routes_monthly_limit, 400),
        )

    def url(self, *, asynchronous: bool = False) -> URL:
        return URL.create(
            "postgresql+psycopg_async" if asynchronous else "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
            query={"connect_timeout": "3"},
        )
