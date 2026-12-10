"""
Client notes (IWS meeting, 10 December 2026; the client profile mock-up).

Lasting facts about a client, kept apart from day-to-day activity so they never get buried: risk appetite,
meeting preference, review frequency, what to avoid, family and goals, how to contact them. "RMs can edit
the client notes directly… Sir will just be reading them."

One row per client. Identity and financial account details (PAN, Aadhaar, bank accounts, holdings) do NOT
belong here: they are refused until IWS compliance has reviewed what may be stored.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_class import Base

# (column, label shown on screen), in display order
FIELDS = (
    ("risk_appetite", "Risk appetite"),
    ("meeting_preference", "Meeting preference"),
    ("review_frequency", "Review frequency"),
    ("avoid", "Avoid"),
    ("family", "Family and goals"),
    ("contact_preference", "How to contact"),
    ("other", "Other"),
)


class ClientNotes(Base):
    __tablename__ = "client_notes"

    lead_id: Mapped[int] = mapped_column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), primary_key=True)
    risk_appetite: Mapped[str | None] = mapped_column(Text, nullable=True)
    meeting_preference: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_frequency: Mapped[str | None] = mapped_column(Text, nullable=True)
    avoid: Mapped[str | None] = mapped_column(Text, nullable=True)
    family: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_preference: Mapped[str | None] = mapped_column(Text, nullable=True)
    other: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=lambda: datetime.now(timezone.utc))
    updated_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
