from pathlib import Path
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ROBIN_", env_file=".env.rebuild", extra="ignore")
    database_url: SecretStr
    books_dir: Path
    web_origin: str = "http://127.0.0.1:5174"
