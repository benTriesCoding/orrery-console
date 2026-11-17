"""Application settings, read from environment variables (requirements 4.4).

The backend is started from the backend/ folder, so the repo-root .env file
is "../.env". A backend/.env (optional) overrides it, and real environment
variables (for example from Docker Compose) override both.

Use get_settings() everywhere; it builds the Settings object once and reuses it.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_VERSION = "0.3.0"
API_V1_PREFIX = "/api/v1"
SUPPORTED_LOCALES: tuple[str, ...] = ("en", "ko")

# This file is backend/app/core/config.py, so parents[3] is the repository root.
REPO_ROOT = Path(__file__).resolve().parents[3]

Locale = Literal["en", "ko"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        env_ignore_empty=True,  # KEY= (empty) means "use the default"
        extra="ignore",  # unknown variables in .env are not an error
        hide_input_in_errors=True,  # never print secret values in error messages
    )

    # --- Data provider (R-1: read only by the provider factory) ---
    orrery_provider: Literal["mock", "external"] = "mock"

    # --- Database ---
    database_url: str = "sqlite+aiosqlite:///./data/orrery.db"

    # --- Security (no defaults for secrets: they must come from .env) ---
    secret_key: SecretStr
    session_idle_hours: int = Field(default=8, ge=1, le=168)
    cookie_secure: bool = False

    # --- Map ---
    map_tile_url: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    map_attribution: str = "&copy; OpenStreetMap contributors"

    # --- Branding (C-6, NFR-BRAND-01) ---
    brand_name: str = "Orrery Console"
    brand_logo_url: str = ""
    brand_primary_color: str = Field(default="#0F766E", pattern=r"^#[0-9A-Fa-f]{6}$")
    default_locale: Locale = "en"

    # --- Simulator (mock provider only; FR-SIM-01: speed 1x-60x) ---
    # SIM_ENABLED=false serves the stored data without running the simulator (the tests do).
    sim_enabled: bool = True
    sim_speed: float = Field(default=1.0, ge=1.0, le=60.0)
    sim_seed: int = 42
    sim_backfill_days: int = Field(default=30, ge=0, le=365)
    # SIM_ALL_DAY=true: every scheduled vehicle serves around the clock and calls also come
    # at night, for demos outside the seeded 06:00-22:00 service hours (D-115).
    sim_all_day: bool = False
    # SIM_ROADS=false: vehicles drive straight lines between stops even in a region whose
    # seed folder has a roads.json (D-190), e.g. to fall back quickly during a demo.
    sim_roads: bool = True
    # SIM_CALLS_PER_DAY: how many calls riders make on a weekday, the same number in every
    # region (D-192, D-197); Saturdays and Sundays keep each region's ratio from its seed
    # demand.json (D-195). Restart to apply.
    sim_calls_per_day: float = Field(default=300.0, ge=0.0, le=5000.0)

    # --- Scheduled changes (FR-ADM-01): how often due changes are looked for, in seconds ---
    change_check_seconds: float = Field(default=15.0, ge=1.0, le=3600.0)

    # --- Demo accounts (used by the Phase 2 seed; NFR-SEC-01: min. 10 characters) ---
    demo_password_admin: SecretStr
    demo_password_region: SecretStr
    demo_password_operator: SecretStr
    demo_password_counselor: SecretStr

    # --- Backend runtime ---
    log_level: LogLevel = "INFO"
    seed_dir: Path = REPO_ROOT / "seed"
    # Uploaded files (operator licences; NFR-SEC-05): outside the web root, served only
    # through authorized endpoints. Relative paths are relative to backend/, like the database.
    upload_dir: Path = Path("data/uploads")

    @field_validator("secret_key")
    @classmethod
    def _check_secret_key(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters")
        return value

    @field_validator(
        "demo_password_admin",
        "demo_password_region",
        "demo_password_operator",
        "demo_password_counselor",
    )
    @classmethod
    def _check_demo_password(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 10:
            raise ValueError("demo passwords must be at least 10 characters")
        return value

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    """Return the settings, built once per process."""
    return Settings()
