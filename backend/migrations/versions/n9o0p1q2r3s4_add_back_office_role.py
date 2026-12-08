"""add_back_office_role

IWS decision C2 (December 2026): a Back Office role that works across every team: it sees every lead,
changes contact details, approves executives' update requests, assigns and transfers leads, creates
tasks for others and sees reports, but cannot delete leads or manage user accounts.

On PostgreSQL the role column is the native enum type "user_role"; this adds the value 'back_office'.
(SQLite, used by the tests, builds the table from the models and needs nothing.)

Revision ID: n9o0p1q2r3s4
Revises: m8n9o0p1q2r3
Create Date: 2026-12-08 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'n9o0p1q2r3s4'
down_revision: Union[str, None] = 'm8n9o0p1q2r3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name != 'postgresql':
        return
    # A new enum value cannot be used inside the transaction that adds it, so add it on its own.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE user_role ADD VALUE IF NOT EXISTS 'back_office'")


def downgrade() -> None:
    # PostgreSQL cannot drop a value from an enum type. Make sure no account still uses it, so the older
    # code (which does not know 'back_office') keeps working: such accounts become managers.
    op.execute("UPDATE users SET role = 'manager' WHERE role = 'back_office'")
