from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- App
    app_name: str = "CamPal"
    environment: str = "development"
    frontend_url: str = "http://localhost:5173"
    backend_url: str = "http://localhost:8000"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # --- Database: PostgreSQL in production (postgresql+psycopg://...),
    # SQLite file for zero-install local development.
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'campusbite.db').as_posix()}"

    # --- CampusBite auth
    # "local": email/password handled by this backend (dev / demo).
    # "supabase": Supabase Auth issues JWTs; the backend verifies them.
    auth_provider: str = "local"
    secret_key: str = "dev-insecure-change-me"
    access_token_minutes: int = 60 * 24 * 7
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    supabase_anon_key: str = ""

    # --- Encryption of third-party tokens at rest (Fernet key, urlsafe base64, 32 bytes)
    token_encryption_key: str = ""

    # --- Swiggy MCP (official). Dynamic Client Registration is used, so no
    # client id/secret is required. SWIGGY_CLIENT_ID may be set if Swiggy
    # issues a pre-registered client for production.
    swiggy_enabled: bool = True
    swiggy_mcp_endpoint: str = "https://mcp.swiggy.com/food"
    swiggy_auth_base: str = "https://mcp.swiggy.com"
    swiggy_oauth_redirect_uri: str = "http://localhost:8000/api/swiggy/oauth/callback"
    swiggy_client_id: str = ""
    swiggy_environment: str = "staging"
    swiggy_order_cap_rupees: int = 1000  # Builders Club v1 hard cap (order-food recipe)
    swiggy_http_timeout_seconds: float = 45.0

    # --- Demo
    seed_demo_data: bool = True
    # Sample restaurants with practice (simulated) checkout, for development and
    # demos. Set false in production: customers then only see live Swiggy data.
    demo_catalogue_enabled: bool = True

    # --- Campuses offered at sign-up (comma-separated slugs)
    allowed_campus_slugs: str = "srm-ist"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
