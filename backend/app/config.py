from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    anthropic_api_key: str = ""
    jev_api_key: str = ""
    database_url: str = "postgresql+psycopg://metis:metis@localhost:5432/metis"
    data_dir: str = "./data"
    model: str = "claude-opus-5-5"


settings = Settings()
