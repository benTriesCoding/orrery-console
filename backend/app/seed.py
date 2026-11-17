"""Command line: load the demo seed into the database.

Run from the backend/ folder, after `alembic upgrade head`:
    python -m app.seed

Loads every region folder in seed/, then the four demo accounts (FR-AUTH-06), then each
region's demo app content (content.json and its images, optional; console data, D-147)
and app versions (app_versions.json, optional; D-156).
Safe to run any number of times: existing records are left untouched, and demo content
deleted in the console stays deleted.
"""

import asyncio
import json
import sys
from enum import Enum
from pathlib import Path

from pydantic import BaseModel, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import SUPPORTED_LOCALES, Settings, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.providers.mock.seed import SeedError, region_folders, seed_region
from app.schemas.common import UtcDatetime
from app.schemas.content import AppVersionIn, FaqIn, HomeContentIn, NoticeIn, PopupIn
from app.schemas.enums import ContentKind
from app.store.accounts import (
    DEMO_ACCOUNTS,
    DEMO_OPERATOR_KEY,
    DEMO_REGION_CODE,
    AccountsReport,
    seed_demo_accounts,
)
from app.store.app_versions import create_version
from app.store.content import SEED_REF_PREFIX, SeedItem, seed_demo_content
from app.store.files import IMAGE_KINDS, MAX_IMAGE_MB, detect_kind
from app.store.models import AppVersionRow

CONTENT_FILE = "content.json"


# Each section of content.json: the kind it holds and the request body it is checked with.
CONTENT_SECTIONS: dict[str, tuple[ContentKind, type[BaseModel]]] = {
    "notices": (ContentKind.NOTICE, NoticeIn),
    "banners": (ContentKind.BANNER, HomeContentIn),
    "spot_bubbles": (ContentKind.SPOT_BUBBLE, HomeContentIn),
    "popups": (ContentKind.POPUP, PopupIn),
    "faq": (ContentKind.FAQ, FaqIn),
}


def _needs_image(kind: ContentKind, values: dict[str, object]) -> bool:
    """Banners and image popups are ON only with an image (D-151, D-154)."""
    return kind == ContentKind.BANNER or (
        kind == ContentKind.POPUP and values.get("popup_type") == "image"
    )


def read_content_seed(folder: Path) -> list[SeedItem]:
    """The demo app content of a region folder (none without a content.json).

    Each item is checked (and a body cleaned) like one registered in the console; an
    "image" is a PNG or JPEG file in the folder, given by its path inside the folder.
    """
    path = folder / CONTENT_FILE
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SeedError(f"{path}: invalid JSON ({exc})") from exc
    unknown = set(data) - set(CONTENT_SECTIONS)
    if unknown:
        raise SeedError(f"{path}: unknown sections {sorted(unknown)}")
    items: list[SeedItem] = []
    keys: set[str] = set()
    for section, (kind, model) in CONTENT_SECTIONS.items():
        for index, entry in enumerate(data.get(section, [])):
            where = f"{folder.name}/{CONTENT_FILE} {section} {index}"
            values = dict(entry)
            key = values.pop("key", None)
            if not isinstance(key, str) or not key or key in keys:
                raise SeedError(f"{where}: needs a unique key")
            keys.add(key)
            image = _seed_image(folder, values.pop("image", None), where)
            try:
                checked = model.model_validate(values)
            except ValidationError as exc:
                raise SeedError(f"{where}: {exc}") from exc
            stored = checked.model_dump(mode="python")
            stored = {
                name: value.value if isinstance(value, Enum) else value
                for name, value in stored.items()
            }
            if stored["locale"] not in SUPPORTED_LOCALES:
                raise SeedError(f"{where}: locale must be one of {', '.join(SUPPORTED_LOCALES)}")
            if _needs_image(kind, stored) and stored["status"] == "on" and image is None:
                raise SeedError(f"{where}: this item needs an image to be ON")
            items.append(SeedItem(key=key, kind=kind, values=stored, image=image))
    return items


def _seed_image(folder: Path, name: object, where: str) -> bytes | None:
    """The bytes of a seed image inside the folder (PNG or JPEG, at most 2 MB)."""
    if name is None:
        return None
    if not isinstance(name, str):
        raise SeedError(f"{where}: image must be a path inside the folder")
    path = (folder / name).resolve()
    if not path.is_relative_to(folder.resolve()) or not path.is_file():
        raise SeedError(f"{where}: image {name!r} not found in the folder")
    content = path.read_bytes()
    if detect_kind(content, IMAGE_KINDS) is None or len(content) > MAX_IMAGE_MB * 1024 * 1024:
        raise SeedError(
            f"{where}: image {name!r} must be a PNG or JPEG of at most {MAX_IMAGE_MB} MB"
        )
    return content


VERSIONS_FILE = "app_versions.json"


def read_versions_seed(folder: Path) -> list[tuple[str, dict[str, object]]]:
    """The demo app versions of a region folder, as (key, values); none without the file.

    Each is checked like a version registered in the console, plus its released_at.
    """
    path = folder / VERSIONS_FILE
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SeedError(f"{path}: invalid JSON ({exc})") from exc
    found: list[tuple[str, dict[str, object]]] = []
    for index, entry in enumerate(data):
        where = f"{folder.name}/{VERSIONS_FILE} {index}"
        values = dict(entry)
        key, released = values.pop("key", None), values.pop("released_at", None)
        if not isinstance(key, str) or not key or any(key == other for other, _ in found):
            raise SeedError(f"{where}: needs a unique key")
        try:
            checked = AppVersionIn.model_validate(values)
            released_at = TypeAdapter(UtcDatetime).validate_python(released)
        except ValidationError as exc:
            raise SeedError(f"{where}: {exc}") from exc
        stored: dict[str, object] = {
            **checked.model_dump(),
            "app": checked.app.value,
            "platform": checked.platform.value,
            "released_at": released_at,
        }
        found.append((key, stored))
    return found


async def seed_versions(session: AsyncSession, folder: Path, region_code: str) -> tuple[int, int]:
    """Add the folder's missing demo app versions; (created, existing). Versions are never
    deleted (D-156), so an existing external_ref is all it takes to skip one."""
    versions = read_versions_seed(folder)
    region_id = await region_id_by_code(session, region_code)
    if not versions or region_id is None:
        return 0, 0
    created = 0
    for key, values in versions:
        ref = SEED_REF_PREFIX + key
        exists = await session.scalar(
            select(AppVersionRow.id).where(
                AppVersionRow.region_id == region_id, AppVersionRow.external_ref == ref
            )
        )
        if exists is None:
            await create_version(session, region_id, values, None, external_ref=ref)
            created += 1
    return created, len(versions) - created


async def seed_content(session: AsyncSession, folder: Path, region_code: str) -> tuple[int, int]:
    """Add the folder's missing demo content to its region; (created, existing)."""
    items = read_content_seed(folder)
    region_id = await region_id_by_code(session, region_code)
    if not items or region_id is None:
        return 0, 0
    return await seed_demo_content(session, region_id, items)


async def seed_accounts(session: AsyncSession, settings: Settings) -> AccountsReport | None:
    """Create the demo accounts in the demo region. None if that region is not seeded."""
    region_id = await region_id_by_code(session, DEMO_REGION_CODE)
    if region_id is None:
        return None
    operator_id = await operator_id_by_seed_key(session, region_id, DEMO_OPERATOR_KEY)
    if operator_id is None:
        return None
    return await seed_demo_accounts(session, settings, region_id=region_id, operator_id=operator_id)


async def run() -> int:
    settings = get_settings()
    folders = region_folders(settings.seed_dir)
    if not folders:
        print(f"No region folders with a region.json in {settings.seed_dir}")
        return 1
    try:
        for folder in folders:
            async with get_sessionmaker()() as session:
                report = await seed_region(session, folder, settings.sim_seed)
                await session.commit()
            print(f"Region {report.region_code} ({folder.name})")
            print(f"  {'table':<18}{'created':>8}{'existing':>10}")
            for table in sorted(set(report.created) | set(report.existing)):
                created = report.created.get(table, 0)
                existing = report.existing.get(table, 0)
                print(f"  {table:<18}{created:>8}{existing:>10}")
            async with get_sessionmaker()() as session:
                created, existing = await seed_content(session, folder, report.region_code)
                await session.commit()
            if created or existing:
                print(f"  {'content_items':<18}{created:>8}{existing:>10}")
            async with get_sessionmaker()() as session:
                created, existing = await seed_versions(session, folder, report.region_code)
                await session.commit()
            if created or existing:
                print(f"  {'app_versions':<18}{created:>8}{existing:>10}")

        async with get_sessionmaker()() as session:
            accounts = await seed_accounts(session, settings)
            await session.commit()
        if accounts is None:
            print(
                f"Demo accounts skipped: region {DEMO_REGION_CODE} with operator "
                f"{DEMO_OPERATOR_KEY!r} is not in the seed"
            )
        else:
            print("Demo accounts (passwords: DEMO_PASSWORD_* in .env)")
            print(f"  {'table':<18}{'created':>8}{'existing':>10}")
            print(f"  {'admin_users':<18}{accounts.created:>8}{accounts.existing:>10}")
            print("  usernames: " + ", ".join(account.username for account in DEMO_ACCOUNTS))
    except OperationalError as exc:
        if "no such table" in str(exc.orig):
            print("The database has no tables yet. Run: alembic upgrade head")
            return 1
        raise
    finally:
        await dispose_engine()
    return 0


def main() -> None:
    try:
        sys.exit(asyncio.run(run()))
    except SeedError as exc:
        print(f"Seed error: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
