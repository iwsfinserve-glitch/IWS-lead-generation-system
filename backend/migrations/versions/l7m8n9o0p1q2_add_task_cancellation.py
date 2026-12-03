"""add_task_cancellation

Tasks can be cancelled with a reason (status "cancelled") instead of being marked done or deleted, so the
history shows what was planned and why it was dropped.

Revision ID: l7m8n9o0p1q2
Revises: k6l7m8n9o0p1
Create Date: 2026-12-03 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'l7m8n9o0p1q2'
down_revision: Union[str, None] = 'k6l7m8n9o0p1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('tasks', sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('tasks', sa.Column('cancel_reason', sa.Text(), nullable=True))


def downgrade() -> None:
    # Cancelled tasks go back to pending so no task is left in a status the old code does not know.
    op.execute("UPDATE tasks SET status = 'needsAction' WHERE status = 'cancelled'")
    op.drop_column('tasks', 'cancel_reason')
    op.drop_column('tasks', 'cancelled_at')
