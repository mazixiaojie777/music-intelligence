from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_env: str = "development"
    app_origin: str = "http://localhost:5173"
    database_url: str = "sqlite+aiosqlite:///./music.sqlite3"
    redis_url: str = ""
    jwt_secret: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = ""
    upload_limit: int = 2 * 1024 * 1024
    import_rows: int = 2000
    netease_link_import_enabled: bool = False

    @property
    def secure(self) -> bool:
        return self.app_env == "production" or self.app_origin.startswith("https://")


settings = Settings()
