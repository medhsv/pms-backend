from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    worker_database_url: str = ""
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 30
    google_client_id: str = ""
    openrouter_api_key: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@example.com"
    frontend_origins: list[str] = ["http://localhost:3000"]
    news_job_interval_hours: int = 4
    news_retention_days: int = 7

    class Config:
        env_file = ".env"


settings = Settings()
