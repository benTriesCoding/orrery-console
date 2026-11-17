"""passenger list index covers the whole default order (Phase 12, NFR-PERF-01, D-185)

The list orders by sign-up time, newest first, then by public ID. With public_id in the
index too, a deep page skips rows inside the index without reading them.

Revision ID: 0009
Revises: 0008
Create Date: 2026-10-24 12:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index("ix_passengers_region_signed_up_at", table_name="passengers")
    op.create_index(
        "ix_passengers_region_signed_up_public",
        "passengers",
        ["region_id", "signed_up_at", "public_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_passengers_region_signed_up_public", table_name="passengers")
    op.create_index(
        "ix_passengers_region_signed_up_at",
        "passengers",
        ["region_id", "signed_up_at"],
        unique=False,
    )
