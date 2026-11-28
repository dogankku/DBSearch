from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./fiyattakip.db"
    secret_key: str = "dev-secret-change-me"

    telegram_bot_token: str = ""
    telegram_bot_username: str = ""

    default_check_interval_min: int = 60
    worker_concurrency: int = 4
    worker_tick_seconds: int = 30
    # True ise tarama işçisi web sunucusunun içinde çalışır (tek servisli barındırma için)
    run_worker_in_web: bool = False

    @field_validator("database_url")
    @classmethod
    def _normalize_db_url(cls, v: str) -> str:
        # Render/Heroku "postgres://" veya "postgresql://" verir; psycopg 3 sürücüsünü kullan
        if v.startswith("postgres://"):
            v = "postgresql://" + v[len("postgres://"):]
        if v.startswith("postgresql://"):
            v = "postgresql+psycopg://" + v[len("postgresql://"):]
        return v


settings = Settings()
