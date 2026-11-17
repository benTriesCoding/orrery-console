"""GET /meta/config: brand, languages, map tiles and provider capabilities (requirements 7.2).

Public (no login), so the login page can use the brand and languages. Values come
from settings (.env), so branding is a configuration change (C-6, NFR-BRAND-01).
"""

from fastapi import APIRouter, Depends

from app.core.config import APP_VERSION, SUPPORTED_LOCALES, get_settings
from app.providers.base import DispatchProvider
from app.providers.factory import get_provider
from app.schemas.meta import BrandConfig, LocaleConfig, MapConfig, MetaConfig, ProviderInfo

router = APIRouter(prefix="/meta", tags=["meta"])


@router.get("/config", response_model=MetaConfig, summary="Branding, languages, map, capabilities")
async def get_config(provider: DispatchProvider = Depends(get_provider)) -> MetaConfig:
    settings = get_settings()
    return MetaConfig(
        version=APP_VERSION,
        brand=BrandConfig(
            name=settings.brand_name,
            logo_url=settings.brand_logo_url or None,
            primary_color=settings.brand_primary_color,
        ),
        locales=LocaleConfig(supported=list(SUPPORTED_LOCALES), default=settings.default_locale),
        map=MapConfig(tile_url=settings.map_tile_url, attribution=settings.map_attribution),
        provider=ProviderInfo(name=provider.name, capabilities=await provider.capabilities()),
    )
