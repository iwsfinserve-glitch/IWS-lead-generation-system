"""
Client calls (IWS meeting, 10 December 2026): "If a client calls, you don't meet him, it's a problem."

A ClientCall records that a client got in touch and expects to be met. It is "met" once an appointment
with that client has taken place after the call; if that has not happened within 2 days it is flagged to
the RM and their manager. The RM may close it without a meeting, giving a reason that stays on record.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_class import Base


class ClientCall(Base):
    __tablename__ = "client_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lead_id: Mapped[int] = mapped_column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    logged_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    called_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                default=lambda: datetime.now(timezone.utc))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True,
                                                       comment="Closed without a meeting")
    closed_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    closed_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True,
                                                        comment="When the RM and manager were told it is overdue")

    __table_args__ = (Index("ix_client_calls_open", "closed_at", "called_at"),)
