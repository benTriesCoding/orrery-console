"""GET /meta/config: what the frontend needs before it draws anything (requirements 7.2, C-6).

Public on purpose: the login page is branded and translated before anyone logs in.
It holds no secrets and nothing about any user.
"""

from pydantic import BaseModel, Field

from app.schemas.common import LocaleCode
from app.schemas.provider import ProviderCapabilities


class BrandConfig(BaseModel):
    name: str = Field(examples=["Orrery Console"])
    logo_url: str | None = Field(description="Empty means: show the name only")
    primary_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$", examples=["#0F766E"])


class LocaleConfig(BaseModel):
    supported: list[LocaleCode] = Field(examples=[["en", "ko"]])
    default: LocaleCode = Field(examples=["en"])


class MapConfig(BaseModel):
    tile_url: str = Field(examples=["https://tile.openstreetmap.org/{z}/{x}/{y}.png"])
    attribution: str


class ProviderInfo(BaseModel):
    name: str = Field(examples=["mock"])
    capabilities: ProviderCapabilities


class MetaConfig(BaseModel):
    version: str
    brand: BrandConfig
    locales: LocaleConfig
    map: MapConfig
    provider: ProviderInfo
