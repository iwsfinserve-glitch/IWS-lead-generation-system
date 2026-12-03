"""add_lead_id_to_tasks

Links each task to the client/lead it is about. Until now the lead was only written into the task title as
"[Lead: Name] ...", so a task created from a client's profile lost its client, and a profile could not list
its tasks.

Existing tasks are linked from that "[Lead: Name]" text, but only when exactly one lead has that exact name.
Tasks whose name matches no lead or several leads are left unlinked (lead_id NULL) rather than guessed.
Titles are not changed.

Revision ID: i4j5k6l7m8n9
Revises: 2fd58aa070b3
Create Date: 2026-12-02 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'i4j5k6l7m8n9'
down_revision: Union[str, None] = '2fd58aa070b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('tasks', sa.Column('lead_id', sa.Integer(), nullable=True))
    op.create_foreign_key(
        'fk_tasks_lead_id_leads', 'tasks', 'leads', ['lead_id'], ['id'], ondelete='SET NULL',
    )
    op.create_index('ix_tasks_lead_id', 'tasks', ['lead_id'])

    # Backfill from the "[Lead: Name] " title prefix; link only unambiguous matches.
    op.execute(
        r"""
        UPDATE tasks AS t
        SET lead_id = m.lead_id
        FROM (
            SELECT t2.id AS task_id, MIN(l.id) AS lead_id, COUNT(*) AS matches
            FROM tasks AS t2
            JOIN leads AS l
              ON l.name = btrim(substring(t2.title FROM '^\[Lead: (.+?)\] '))
            WHERE t2.lead_id IS NULL
            GROUP BY t2.id
        ) AS m
        WHERE t.id = m.task_id AND m.matches = 1
        """
    )


def downgrade() -> None:
    op.drop_index('ix_tasks_lead_id', table_name='tasks')
    op.drop_constraint('fk_tasks_lead_id_leads', 'tasks', type_='foreignkey')
    op.drop_column('tasks', 'lead_id')
