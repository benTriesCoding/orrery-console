"""Find seeded MockProvider records by their seed keys.

The demo-account seed (app/store/accounts.py) needs the IDs of the demo region and
operator. Only modules inside app/providers/mock/ may read these tables (C-5),
so the lookups live here.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.providers.mock.models import OperatorRow, RegionRow


async def region_id_by_code(session: AsyncSession, code: str) -> str | None:
    return await session.scalar(select(RegionRow.id).where(RegionRow.code == code))


async def operator_id_by_seed_key(session: AsyncSession, region_id: str, key: str) -> str | None:
    """The operator loaded from operators.json with this "key" (external_ref "seed:<key>")."""
    return await session.scalar(
        select(OperatorRow.id).where(
            OperatorRow.region_id == region_id, OperatorRow.external_ref == f"seed:{key}"
        )
    )
