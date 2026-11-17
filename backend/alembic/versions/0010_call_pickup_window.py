"""the pickup window offered to a rider (Phase 13.4, D-194)

An on-demand call gets its window when a vehicle is first found for it, a reservation when
it is booked. Both columns stay empty for older calls and for calls that never got a window.

Revision ID: 0010
Revises: 0009
Create Date: 2026-10-27 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("calls") as batch:
        batch.add_column(sa.Column("pickup_window_from", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(
            sa.Column("pickup_window_until", sa.DateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("calls") as batch:
        batch.drop_column("pickup_window_until")
        batch.drop_column("pickup_window_from")
