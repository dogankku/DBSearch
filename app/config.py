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


settings = Settings()
