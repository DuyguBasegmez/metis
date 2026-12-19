from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    anthropic_api_key: str = ""
    # Used only when ANTHROPIC_API_KEY is empty: same Messages API format via OpenRouter.
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api"
    jev_api_key: str = ""  # unused: Jev runs through OpenRouter's decisions endpoint with OPENROUTER_API_KEY
    reflect_model: str = ""  # pedagogical memory; empty: Haiku on the configured provider
    jev_model: str = "typesafe/jev-1.16"
    jev_enabled: bool = True  # False: the gate uses rules only (eval comparison, or if Jev misbehaves)
    # Session cookie only over HTTPS. Set COOKIE_SECURE=false only for plain-http local dev outside localhost.
    cookie_secure: bool = True
    database_url: str = "postgresql+psycopg://metis:metis@localhost:5432/metis"
    data_dir: str = "./data"
    model: str = "claude-opus-5-5"  # on OpenRouter: anthropic/claude-opus-5.5, anthropic/claude-haiku-5.5
    effort: str = "medium"
    # Frontend development only: without an LLM key, replay the SCOPE 4.5 example turn instead of
    # returning "AI unavailable". Never set on the server: canned AI answers cost points.
    mock_tutor: bool = False
    # Earliest moment (s without input on a page) the gate may offer help (SCOPE 3). 30 for the demo:
    # the client sends page_dwell at 30 s, then every 60 s. Real use: ~240.
    proactive_dwell_s: float = 30.0  # output_config.effort: low | medium | high | xhigh | max


settings = Settings()
