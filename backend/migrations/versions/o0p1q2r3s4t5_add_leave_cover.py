"""add_leave_cover

IWS call, 10 December 2026: when an RM is away, their clients are handed to a colleague until a return
date and then given back automatically. Two new tables; nothing existing changes.

Revision ID: o0p1q2r3s4t5
Revises: n9o0p1q2r3s4
Create Date: 2026-12-10 16:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'o0p1q2r3s4t5'
down_revision: Union[str, None] = 'n9o0p1q2r3s4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'rep_covers',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('away_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('cover_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('created_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('return_date', sa.Date(), nullable=False, comment='Clients go back at the start of this day (India time)'),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='active', comment='active | ended'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('ended_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True,
                  comment='NULL when ended automatically on the return date'),
    )
    op.create_index('ix_rep_covers_away_user_id', 'rep_covers', ['away_user_id'])
    op.create_index('ix_rep_covers_cover_user_id', 'rep_covers', ['cover_user_id'])
    op.create_index('ix_rep_covers_status_return', 'rep_covers', ['status', 'return_date'])
    op.create_table(
        'rep_cover_leads',
        sa.Column('cover_id', sa.Integer(), sa.ForeignKey('rep_covers.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('lead_id', sa.Integer(), sa.ForeignKey('leads.id', ondelete='CASCADE'), primary_key=True),
    )


def downgrade() -> None:
    # Before removing the tables, give any client still on cover back to the person who was away, so the
    # older code (which knows nothing about covers) leaves every client with its usual RM.
    op.execute("""
        UPDATE leads SET assigned_rep_id = (
            SELECT c.away_user_id FROM rep_covers c JOIN rep_cover_leads cl ON cl.cover_id = c.id
            WHERE cl.lead_id = leads.id AND c.status = 'active' AND leads.assigned_rep_id = c.cover_user_id
            LIMIT 1)
        WHERE id IN (
            SELECT cl.lead_id FROM rep_cover_leads cl JOIN rep_covers c ON c.id = cl.cover_id
            WHERE c.status = 'active' AND leads.assigned_rep_id = c.cover_user_id)
    """)
    op.drop_table('rep_cover_leads')
    op.drop_index('ix_rep_covers_status_return', table_name='rep_covers')
    op.drop_index('ix_rep_covers_cover_user_id', table_name='rep_covers')
    op.drop_index('ix_rep_covers_away_user_id', table_name='rep_covers')
    op.drop_table('rep_covers')
