"""add_client_emails

IWS, December 2026: client email history from Gmail (Google Workspace; RMs share fin@ / fin2@). One new
table that keeps the subject, Gmail's short snippet, sender, recipients and time of emails to or from a
client, fetched on request from the mailbox the person connected. Nothing existing changes.

Revision ID: s4t5u6v7w8x9
Revises: r3s4t5u6v7w8
Create Date: 2026-12-19 15:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 's4t5u6v7w8x9'
down_revision: Union[str, None] = 'r3s4t5u6v7w8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'client_emails',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('lead_id', sa.Integer(), sa.ForeignKey('leads.id', ondelete='CASCADE'), nullable=False),
        sa.Column('mailbox_user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('mailbox_address', sa.String(length=320), nullable=False, comment='Gmail account it came from'),
        sa.Column('gmail_id', sa.String(length=64), nullable=False),
        sa.Column('thread_id', sa.String(length=64), nullable=True),
        sa.Column('direction', sa.String(length=3), nullable=False, comment='in (from client) | out (to client)'),
        sa.Column('from_addr', sa.String(length=320), nullable=True),
        sa.Column('to_addr', sa.Text(), nullable=True),
        sa.Column('subject', sa.String(length=500), nullable=True),
        sa.Column('snippet', sa.Text(), nullable=True),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('lead_id', 'mailbox_address', 'gmail_id', name='uq_client_emails_msg'),
    )
    op.create_index('ix_client_emails_lead_id', 'client_emails', ['lead_id'])
    op.create_index('ix_client_emails_sent_at', 'client_emails', ['sent_at'])


def downgrade() -> None:
    op.drop_index('ix_client_emails_sent_at', table_name='client_emails')
    op.drop_index('ix_client_emails_lead_id', table_name='client_emails')
    op.drop_table('client_emails')
