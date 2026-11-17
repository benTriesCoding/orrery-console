"""The sidebar's favorite pages (FR-SHELL-02), stored per user in the console store.

    GET /auth/me/favorites   any logged-in user   the starred page keys, in order
    PUT /auth/me/favorites   any logged-in user   replace the list (CSRF token required)

Favorites belong to the user, not to a region or role, so there is no permission check
beyond being logged in; a user only ever reads and writes their own list. Page keys
are not checked against the navigation: the UI shows only pages it knows and the user
may open, so a key of a page that is removed later or not allowed for the role is harmless.
Starring is a personal setting, like the language, so it is not written to the audit log.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Authenticated, get_authenticated
from app.core.db import get_session
from app.schemas.auth import Favorites, FavoritesIn
from app.store.models import FavoriteRow

router = APIRouter(prefix="/auth", tags=["auth"])


async def _favorites(db: AsyncSession, user_id: str) -> Favorites:
    statement = (
        select(FavoriteRow.page_key)
        .where(FavoriteRow.user_id == user_id)
        .order_by(FavoriteRow.sort_order, FavoriteRow.created_at)
    )
    return Favorites(page_keys=list((await db.scalars(statement)).all()))


@router.get("/me/favorites", response_model=Favorites, summary="Your favorite pages")
async def get_my_favorites(
    auth: Authenticated = Depends(get_authenticated),
    db: AsyncSession = Depends(get_session),
) -> Favorites:
    return await _favorites(db, auth.user.id)


@router.put("/me/favorites", response_model=Favorites, summary="Replace your favorite pages")
async def put_my_favorites(
    body: FavoritesIn,
    auth: Authenticated = Depends(get_authenticated),
    db: AsyncSession = Depends(get_session),
) -> Favorites:
    """The list in the body becomes the whole list, in that order."""
    await db.execute(delete(FavoriteRow).where(FavoriteRow.user_id == auth.user.id))
    db.add_all(
        FavoriteRow(user_id=auth.user.id, page_key=key, sort_order=index)
        for index, key in enumerate(body.page_keys)
    )
    await db.commit()
    return await _favorites(db, auth.user.id)
