from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, NonNegativeInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Limits(BaseModel):
    minute: NonNegativeInt = 0
    day: NonNegativeInt = 0
    month: NonNegativeInt = 0


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="COMMUTE_", extra="ignore", hide_input_in_errors=True
    )
    db_password: SecretStr = SecretStr("")
    db_port: int = Field(default=55432, gt=0, le=65535)
    db_name: Literal["commute_dev", "commute_test"] = "commute_dev"
    offline: bool = True
    telegram_token: SecretStr = SecretStr("")
    address_book: Path = Path(".local/addresses.json")
    limits: dict[str, Limits] = Field(default_factory=dict)

    def url(self, *, asynchronous: bool = False) -> URL:
        return URL.create(
            "postgresql+psycopg_async" if asynchronous else "postgresql+psycopg",
            username="commute",
            password=self.db_password.get_secret_value(),
            host="127.0.0.1",
            port=self.db_port,
            database=self.db_name,
            query={"connect_timeout": "3"},
        )
