"""index for the passenger list's default order (Phase 12.4, NFR-PERF-01)

Revision ID: 0008
Revises: 0007
Create Date: 2026-10-24 04:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_passengers_region_signed_up_at",
        "passengers",
        ["region_id", "signed_up_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_passengers_region_signed_up_at", table_name="passengers")
