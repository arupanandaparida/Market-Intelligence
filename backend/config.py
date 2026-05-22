from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    kite_api_key: str = ""
    kite_api_secret: str = ""
    kite_access_token: str = ""

    database_url: str = "postgresql+asyncpg://postgres:Arupa7504@localhost:5432/stockintel"
    redis_url: str = "redis://localhost:6379"

    secret_key: str = "changeme"
    environment: str = "development"
    openai_api_key: str = ""

    class Config:
        env_file = ".env"
        

settings = Settings()
