"""Console users as other parts of the console show them (requirements 4.1: users are console data).

Pages show who changed something by the user's display name ("Last modified", "Answered
by"), while the records only keep the user's ID.
"""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.store.models import AdminUserRow


async def display_names(db: AsyncSession, user_ids: Iterable[str | None]) -> dict[str, str]:
    """{user ID: display name} for the given IDs (unknown IDs and None are left out)."""
    wanted = {user_id for user_id in user_ids if user_id}
    if not wanted:
        return {}
    rows = await db.execute(
        select(AdminUserRow.id, AdminUserRow.display_name).where(AdminUserRow.id.in_(wanted))
    )
    return {row.id: row.display_name for row in rows}
