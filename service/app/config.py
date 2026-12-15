from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")
    database_url: SecretStr = Field()
    admin_email: str = ""
    admin_password: SecretStr = SecretStr("")
    session_secret: SecretStr = SecretStr("")
    config_encryption_key: SecretStr = SecretStr("")
    session_ttl_seconds: int = Field(28800, ge=60, le=2592000)
    app_origin: str = "http://localhost:3000"
    app_mode: Literal["fixture", "live"] = "fixture"
    synthetic_intelligence_enabled: bool = False
    cors_origins: list[str] = ["http://localhost:3000"]
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = ""
    openai_search_model: str = ""
    holiday_base_url: str = "https://date.nager.at/api/v3"
    kibo_region: str = "US"
    demo_region: str = "IN"
    forecast_horizon_days: int = Field(90, ge=1, le=180)
    scheduler_enabled: bool = False
    scheduler_demo_enabled: bool = False
    analysis_timezone: str = "Asia/Kolkata"
    demo_as_of: date = "2027-01-01"


settings = Settings()
