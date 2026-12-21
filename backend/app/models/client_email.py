"""
Client email history from Gmail (IWS, December 2026: Google Workspace @iws.co.com; RMs share the
company mailboxes fin@ and fin2@ in the CRM, so one mailbox can be connected by several staff).

Emails an RM sends from the CRM are already on the client's Activity. This table adds the ones written
in Gmail itself, to or from the client's address, so the history is complete when a colleague covers or
a manager looks. Only the subject, the first lines (Gmail's snippet), who and when are kept: never the
full text or attachments. Rows are fetched only when someone clicks "Fetch from Gmail", and only from
the mailbox THAT person connected to Google (mailbox_address); mailbox_user_id is who fetched. One email
is stored once per mailbox, even when several people share that mailbox.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_class import Base


class ClientEmail(Base):
    __tablename__ = "client_emails"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lead_id: Mapped[int] = mapped_column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    mailbox_user_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    mailbox_address: Mapped[str] = mapped_column(String(320), nullable=False, comment="Gmail account it came from")
    gmail_id: Mapped[str] = mapped_column(String(64), nullable=False)
    thread_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    direction: Mapped[str] = mapped_column(String(3), nullable=False, comment="in (from client) | out (to client)")
    from_addr: Mapped[str | None] = mapped_column(String(320), nullable=True)
    to_addr: Mapped[str | None] = mapped_column(Text, nullable=True)
    subject: Mapped[str | None] = mapped_column(String(500), nullable=True)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=lambda: datetime.now(timezone.utc))

    __table_args__ = (UniqueConstraint("lead_id", "mailbox_address", "gmail_id", name="uq_client_emails_msg"),)
