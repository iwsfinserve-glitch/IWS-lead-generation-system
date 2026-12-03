"""add_lead_sources_and_source_detail

Staff could only pick scraped lists or "Existing Client" as a lead's source. This adds the everyday sources
and a free-text detail (required in the app for Referral and Other, e.g. who referred the lead).

- leads.source_detail (nullable text, 255).
- New lead_sources rows, added only if no source with the same name (case-insensitive) exists:
  Website, Referral, Walk-in, Phone Enquiry, Social Media, Other. All start at "medium" priority;
  managers can change a source's priority in the app.
  The existing automatic "SEO" source used by the website form is left as it is.

Downgrade removes the column and the new sources only if no lead uses them.

Revision ID: k6l7m8n9o0p1
Revises: j5k6l7m8n9o0
Create Date: 2026-12-02 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'k6l7m8n9o0p1'
down_revision: Union[str, None] = 'j5k6l7m8n9o0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_SOURCES = ('Website', 'Referral', 'Walk-in', 'Phone Enquiry', 'Social Media', 'Other')


def upgrade() -> None:
    op.add_column('leads', sa.Column('source_detail', sa.String(length=255), nullable=True))
    conn = op.get_bind()
    for name in NEW_SOURCES:
        conn.execute(
            sa.text(
                "INSERT INTO lead_sources (name, priority, created_at) "
                "SELECT CAST(:name AS VARCHAR), 'medium', now() "
                "WHERE NOT EXISTS (SELECT 1 FROM lead_sources WHERE lower(name) = lower(CAST(:name AS VARCHAR)))"
            ),
            {"name": name},
        )


def downgrade() -> None:
    conn = op.get_bind()
    for name in NEW_SOURCES:
        conn.execute(
            sa.text(
                "DELETE FROM lead_sources WHERE name = :name "
                "AND NOT EXISTS (SELECT 1 FROM leads WHERE leads.source_id = lead_sources.id)"
            ),
            {"name": name},
        )
    op.drop_column('leads', 'source_detail')
