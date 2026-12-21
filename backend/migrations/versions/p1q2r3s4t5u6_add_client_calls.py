"""add_client_calls

IWS meeting, 10 December 2026: flag a client who called but was not met within 2 days. One new table;
nothing existing changes.

Revision ID: p1q2r3s4t5u6
Revises: o0p1q2r3s4t5
Create Date: 2026-12-10 18:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'p1q2r3s4t5u6'
down_revision: Union[str, None] = 'o0p1q2r3s4t5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'client_calls',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('lead_id', sa.Integer(), sa.ForeignKey('leads.id', ondelete='CASCADE'), nullable=False),
        sa.Column('logged_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('called_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True, comment='Closed without a meeting'),
        sa.Column('closed_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('closed_reason', sa.Text(), nullable=True),
        sa.Column('alerted_at', sa.DateTime(timezone=True), nullable=True,
                  comment='When the RM and manager were told it is overdue'),
    )
    op.create_index('ix_client_calls_lead_id', 'client_calls', ['lead_id'])
    op.create_index('ix_client_calls_open', 'client_calls', ['closed_at', 'called_at'])


def downgrade() -> None:
    op.drop_index('ix_client_calls_open', table_name='client_calls')
    op.drop_index('ix_client_calls_lead_id', table_name='client_calls')
    op.drop_table('client_calls')
