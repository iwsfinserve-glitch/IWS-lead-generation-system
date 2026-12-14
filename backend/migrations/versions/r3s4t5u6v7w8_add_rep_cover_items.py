"""add_rep_cover_items

IWS answer, 14 December 2026: during leave cover the away RM's open tasks go to the colleague, and the
meetings the RM ticks. This table remembers exactly which tasks and appointments moved, so only those
are given back on the return date. One new table; nothing existing changes.

Revision ID: r3s4t5u6v7w8
Revises: q2r3s4t5u6v7
Create Date: 2026-12-14 15:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'r3s4t5u6v7w8'
down_revision: Union[str, None] = 'q2r3s4t5u6v7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'rep_cover_items',
        sa.Column('cover_id', sa.Integer(), sa.ForeignKey('rep_covers.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('kind', sa.String(length=20), primary_key=True, comment='task | appointment'),
        sa.Column('item_id', sa.Integer(), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table('rep_cover_items')
