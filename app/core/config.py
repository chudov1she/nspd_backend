from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "NSPD Backend"
    app_version: str = "0.1.0"
    api_prefix: str = "/api/v1"

    database_url: str = "sqlite:///./nspd.db"

    secret_key: str = "change-me-in-production"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 30
    algorithm: str = "HS256"

    admin_email: str = "admin@example.com"
    admin_password: str | None = None
    admin_name: str = "Admin"

    task_execution_mode: str = "emulated"
    rosreestr_api_key: str | None = None
    rosreestr_api_url: str = "https://api-cloud.ru/api/rosreestr.php"
    rosreestr_lk_api_url: str = "https://api-cloud.ru/api/apilk.php"
    rosreestr_timeout_seconds: int = 120
    api_simulation_mode: bool = True
    use_map_generation: bool = False
    object_storage_enabled: bool = False
    object_storage_provider: str = "s3"
    object_storage_endpoint_url: str | None = None
    object_storage_region: str = "ru-central1"
    object_storage_bucket: str | None = None
    object_storage_access_key: str | None = None
    object_storage_secret_key: str | None = None
    object_storage_public_base_url: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )


settings = Settings()
