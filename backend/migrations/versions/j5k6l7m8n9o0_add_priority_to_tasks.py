"""add_priority_to_tasks

Adds a priority (high | medium | low) to tasks. Existing tasks become "medium".

Revision ID: j5k6l7m8n9o0
Revises: i4j5k6l7m8n9
Create Date: 2026-12-02 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'j5k6l7m8n9o0'
down_revision: Union[str, None] = 'i4j5k6l7m8n9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'tasks',
        sa.Column('priority', sa.String(length=10), nullable=False, server_default='medium'),
    )
    op.create_check_constraint(
        'ck_tasks_priority', 'tasks', "priority IN ('high', 'medium', 'low')",
    )


def downgrade() -> None:
    op.drop_constraint('ck_tasks_priority', 'tasks', type_='check')
    op.drop_column('tasks', 'priority')
