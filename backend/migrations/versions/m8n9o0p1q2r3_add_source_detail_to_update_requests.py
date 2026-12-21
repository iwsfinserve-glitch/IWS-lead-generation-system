"""add_source_detail_to_update_requests

Sales reps cannot change a lead's source directly; they send an update request to their manager. The
request now carries the source detail too (e.g. who referred the lead), so a rep can move a lead to
Referral / Other, or correct the detail, through the same approval step.

Revision ID: m8n9o0p1q2r3
Revises: l7m8n9o0p1q2
Create Date: 2026-12-03 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'm8n9o0p1q2r3'
down_revision: Union[str, None] = 'l7m8n9o0p1q2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('lead_update_requests', sa.Column('proposed_source_detail', sa.String(length=255), nullable=True))
    op.add_column('lead_update_requests', sa.Column('current_source_detail', sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column('lead_update_requests', 'current_source_detail')
    op.drop_column('lead_update_requests', 'proposed_source_detail')
