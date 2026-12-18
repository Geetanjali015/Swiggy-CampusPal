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

    # --- Database pool (per process). Budget: instances x WEB_CONCURRENCY x
    # (DB_POOL_SIZE + DB_MAX_OVERFLOW) + worker pool must stay under the
    # PostgreSQL / Supabase pooler connection limit. See docs/DEPLOYMENT.md.
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_pool_timeout_seconds: int = 10
    db_pool_recycle_seconds: int = 1800
    db_statement_timeout_ms: int = 15000
    # true when DATABASE_URL points at Supabase's transaction-mode pooler
    # (port 6543), which does not support prepared statements.
    db_transaction_pooler: bool = False

    # --- Redis (cache, rate limits, locks, realtime fan-out, ARQ queue).
    # Empty = not configured: single-process mode (development only).
    redis_url: str = ""
    redis_timeout_seconds: float = 2.0
    redis_key_prefix: str = "campal"
    # "worker": scheduled jobs run in the ARQ worker (production).
    # "inprocess": the API runs the Swiggy order watcher itself (dev, no Redis).
    # "auto": worker when REDIS_URL is set, otherwise inprocess.
    background_mode: str = "auto"

    # --- HTTP
    request_timeout_seconds: float = 60.0  # Swiggy tools may take up to SWIGGY_HTTP_TIMEOUT_SECONDS
    rate_limit_enabled: bool = True
    rate_limit_auth_per_minute: int = 20
    rate_limit_writes_per_minute: int = 240
    # Header that carries the real client IP when behind a trusted proxy (Cloudflare).
    client_ip_header: str = ""

    # --- Observability
    log_level: str = "INFO"
    log_format: str = "auto"  # json | text | auto (json outside development)
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.05
    release: str = ""
    otel_enabled: bool = False  # also needs OTEL_EXPORTER_OTLP_ENDPOINT

    # --- Member contributions. "manual" = members pay the organizer directly and the
    # organizer confirms receipt. No payment gateway is integrated yet.
    payment_provider: str = "manual"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def is_production(self) -> bool:
        return self.environment in ("production", "staging")

    @property
    def jobs_in_worker(self) -> bool:
        if self.background_mode == "auto":
            return bool(self.redis_url)
        return self.background_mode == "worker"

    @property
    def json_logs(self) -> bool:
        return self.log_format == "json" or (self.log_format == "auto" and self.environment not in ("development", "test"))

    def problems(self) -> list[str]:
        """Configuration that is unsafe or incomplete for production/staging."""
        out: list[str] = []
        if not self.is_production:
            return out
        if self.secret_key.startswith("dev-") or len(self.secret_key) < 32:
            out.append("SECRET_KEY must be a long random value")
        if not self.token_encryption_key:
            out.append("TOKEN_ENCRYPTION_KEY is required")
        if self.is_sqlite:
            out.append("DATABASE_URL must point at PostgreSQL")
        if not self.redis_url:
            out.append("REDIS_URL is required (rate limits, locks, realtime fan-out, jobs)")
        if any(o == "*" or o.startswith("http://") for o in self.cors_origin_list):
            out.append("CORS_ORIGINS must list exact https origins")
        if not self.frontend_url.startswith("https://"):
            out.append("FRONTEND_URL must be https")
        if self.auth_provider == "supabase" and not (self.supabase_url and self.supabase_jwt_secret):
            out.append("SUPABASE_URL and SUPABASE_JWT_SECRET are required for AUTH_PROVIDER=supabase")
        if self.environment == "production" and (self.seed_demo_data or self.demo_catalogue_enabled):
            out.append("SEED_DEMO_DATA and DEMO_CATALOGUE_ENABLED must be false in production (demo and real mode stay separate)")
        if self.background_mode == "inprocess":
            out.append("BACKGROUND_MODE=inprocess runs jobs inside every API instance; use the worker")
        return out


@lru_cache
def get_settings() -> Settings:
    return Settings()
