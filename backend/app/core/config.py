from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development", alias="APP_ENV")
    app_name: str = "Enterprise Compliance Agent"
    app_cors_origins: str = Field(default="http://localhost:5173", alias="APP_CORS_ORIGINS")
    persistence_provider: str = Field(default="sqlite", alias="APP_PERSISTENCE_PROVIDER")
    sqlite_database_path: str = Field(default="app.db", alias="APP_SQLITE_DATABASE_PATH")
    cosmos_endpoint: str | None = Field(default=None, alias="COSMOS_ENDPOINT")
    cosmos_database_name: str = Field(default="chatbot", alias="COSMOS_DATABASE_NAME")
    cosmos_container_name: str = Field(
        default="conversations",
        alias="COSMOS_CONVERSATIONS_CONTAINER",
    )

    azure_ad_instance: str = Field(
        default="https://login.microsoftonline.com/",
        alias="AzureAd__Instance",
    )
    azure_ad_tenant_id: str = Field(alias="AzureAd__TenantId")
    azure_ad_client_id: str = Field(alias="AzureAd__ClientId")
    azure_ad_audience: str | None = Field(default=None, alias="AzureAd__Audience")
    azure_ad_required_scopes: str = Field(default="Chat.ReadWrite", alias="AzureAd__RequiredScopes")

    ai_agent_endpoint: str = Field(alias="AI_AGENT_ENDPOINT")
    ai_agent_id: str = Field(alias="AI_AGENT_ID")

    @computed_field
    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.app_cors_origins.split(",") if origin.strip()]

    @computed_field
    @property
    def azure_ad_authority(self) -> str:
        return f"{self.azure_ad_instance.rstrip('/')}/{self.azure_ad_tenant_id}"

    @computed_field
    @property
    def azure_ad_issuer(self) -> str:
        return f"{self.azure_ad_authority}/v2.0"

    @computed_field
    @property
    def azure_ad_valid_issuers(self) -> set[str]:
        tenant = self.azure_ad_tenant_id.strip()
        authority = self.azure_ad_authority.rstrip("/")
        return {
            f"{authority}/v2.0",
            f"{authority}/v2.0/",
            f"{authority}/",
            f"https://sts.windows.net/{tenant}/",
        }

    @computed_field
    @property
    def azure_ad_jwks_uri(self) -> str:
        return f"{self.azure_ad_authority}/discovery/v2.0/keys"

    @computed_field
    @property
    def api_audiences(self) -> list[str]:
        client_id = self.azure_ad_client_id
        audience = self.azure_ad_audience or f"api://{client_id}"
        return [client_id, audience]

    @computed_field
    @property
    def required_scopes(self) -> set[str]:
        return {
            scope.strip()
            for scope in self.azure_ad_required_scopes.split(",")
            if scope.strip()
        }

    @computed_field
    @property
    def is_development(self) -> bool:
        return self.app_env.lower() == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
