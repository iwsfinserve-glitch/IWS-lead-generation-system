"""
Leave cover (IWS call, 10 December 2026).

When an RM is away (leave, illness, maternity leave), their clients are handed to a colleague until a
return date, so the colleague sees every client's notes and emails and can carry on.
On the return date the clients go back automatically.

IWS answer, 14 Dec 2026: the away RM's open tasks go to the colleague too; meetings move only if the
person arranging the cover ticks them (the RM decides which ones the colleague should attend).

RepCover       — one handover: who is away, who covers, until when.
RepCoverLead   — exactly which clients the handover moved, so only those are given back.
RepCoverItem   — exactly which tasks and appointments it moved (kind = task | appointment).
"""

from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base


class RepCover(Base):
    __tablename__ = "rep_covers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    away_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    cover_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    return_date: Mapped[date] = mapped_column(Date, nullable=False, comment="Clients go back at the start of this day (India time)")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active",
                                        comment="active | ended")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=lambda: datetime.now(timezone.utc))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
                                                    comment="NULL when ended automatically on the return date")

    leads: Mapped[list["RepCoverLead"]] = relationship(back_populates="cover", cascade="all, delete-orphan", lazy="selectin")
    items: Mapped[list["RepCoverItem"]] = relationship(back_populates="cover", cascade="all, delete-orphan", lazy="selectin")

    __table_args__ = (Index("ix_rep_covers_status_return", "status", "return_date"),)


class RepCoverLead(Base):
    __tablename__ = "rep_cover_leads"

    cover_id: Mapped[int] = mapped_column(Integer, ForeignKey("rep_covers.id", ondelete="CASCADE"), primary_key=True)
    lead_id: Mapped[int] = mapped_column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), primary_key=True)

    cover: Mapped[RepCover] = relationship(back_populates="leads")


class RepCoverItem(Base):
    __tablename__ = "rep_cover_items"

    cover_id: Mapped[int] = mapped_column(Integer, ForeignKey("rep_covers.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), primary_key=True, comment="task | appointment")
    item_id: Mapped[int] = mapped_column(Integer, primary_key=True)

    cover: Mapped[RepCover] = relationship(back_populates="items")
