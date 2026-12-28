from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings are read from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./equipment.db"
    # Required for every write. There is no default so it cannot be forgotten in production.
    api_key: str


settings = Settings()
