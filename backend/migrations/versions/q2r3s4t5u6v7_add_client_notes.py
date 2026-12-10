"""add_client_notes

IWS meeting, 10 December 2026: lasting client notes (risk appetite, meeting preference, review frequency,
what to avoid, family and goals, how to contact), edited by the RM and read by the manager. One new
table; nothing existing changes.

Revision ID: q2r3s4t5u6v7
Revises: p1q2r3s4t5u6
Create Date: 2026-12-10 20:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'q2r3s4t5u6v7'
down_revision: Union[str, None] = 'p1q2r3s4t5u6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TEXT_FIELDS = ('risk_appetite', 'meeting_preference', 'review_frequency', 'avoid', 'family', 'contact_preference', 'other')


def upgrade() -> None:
    op.create_table(
        'client_notes',
        sa.Column('lead_id', sa.Integer(), sa.ForeignKey('leads.id', ondelete='CASCADE'), primary_key=True),
        *[sa.Column(name, sa.Text(), nullable=True) for name in TEXT_FIELDS],
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_by_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('client_notes')
