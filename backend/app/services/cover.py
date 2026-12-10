"""
Leave cover: hand an away RM's clients to a colleague, and give them back (IWS call, 10 December 2026).

Used by the /covers endpoints and by the scheduler job that ends covers on their return date.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cover import RepCover, RepCoverLead
from app.models.enums import LeadStatus
from app.models.interaction import LeadTimeline
from app.models.lead import Lead
from app.models.user import User
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5, minutes=30))


def today_ist():
    return datetime.now(IST).date()


async def start_cover(db: AsyncSession, *, away: User, cover: User, return_date, reason: str | None, by: User) -> RepCover:
    """Move every client of `away` to `cover` and remember which ones moved. Commits."""
    record = RepCover(away_user_id=away.id, cover_user_id=cover.id, created_by_id=by.id, return_date=return_date,
                      reason=(reason or "").strip() or None, status="active")
    db.add(record)
    await db.flush()

    leads = (await db.execute(select(Lead).where(Lead.assigned_rep_id == away.id, Lead.status != LeadStatus.unassigned))).scalars().all()
    back_on = return_date.strftime("%d %b %Y").lstrip("0")
    for lead in leads:
        lead.assigned_rep_id = cover.id
        db.add(RepCoverLead(cover_id=record.id, lead_id=lead.id))
        db.add(LeadTimeline(lead_id=lead.id, user_id=by.id, event_type="lead_transferred", event_metadata={
            "old_rep_id": away.id, "new_rep_id": cover.id, "assigned_to": cover.name, "method": "leave_cover",
            "transferred_by": by.name,
            "reason": f"Covering for {away.name} until {back_on}" + (f" ({record.reason})" if record.reason else ""),
        }))

    await create_notification(db, user_id=cover.id, title="You are covering for a colleague", notification_type="Leads",
                              message=f"{away.name}'s {len(leads)} client(s) are with you until {back_on}. "
                                      f"You can see their notes, emails and WhatsApp history.")
    if by.id != away.id:
        await create_notification(db, user_id=away.id, title="Your clients are covered", notification_type="Leads",
                                  message=f"{cover.name} is looking after your {len(leads)} client(s) until {back_on}. "
                                          f"They come back to you automatically on that day.")
    if away.manager_id and away.manager_id not in (by.id, cover.id):
        await create_notification(db, user_id=away.manager_id, title="Leave cover started", notification_type="Leads",
                                  message=f"{cover.name} is covering {away.name}'s {len(leads)} client(s) until {back_on}.")
    await db.commit()
    await db.refresh(record)
    logger.info("Leave cover %s started: %s -> %s, %d leads, until %s", record.id, away.id, cover.id, len(leads), return_date)
    return record


async def end_cover(db: AsyncSession, record: RepCover, *, by: User | None) -> tuple[int, int]:
    """Give the clients back. A client someone has since moved to a third person stays there.
    Returns (given back, left where they are). Commits."""
    away = await db.get(User, record.away_user_id)
    cover = await db.get(User, record.cover_user_id)
    lead_ids = [cl.lead_id for cl in record.leads]
    leads = (await db.execute(select(Lead).where(Lead.id.in_(lead_ids)))).scalars().all() if lead_ids else []
    back, stayed = 0, 0
    for lead in leads:
        if lead.assigned_rep_id != record.cover_user_id:
            stayed += 1
            continue
        lead.assigned_rep_id = record.away_user_id
        back += 1
        db.add(LeadTimeline(lead_id=lead.id, user_id=by.id if by else record.away_user_id, event_type="lead_transferred",
                            event_metadata={
                                "old_rep_id": record.cover_user_id, "new_rep_id": record.away_user_id,
                                "assigned_to": away.name if away else "", "method": "leave_cover_ended",
                                "transferred_by": by.name if by else "Automatic (return date)",
                                "reason": f"{away.name if away else 'The RM'} is back; leave cover ended",
                            }))
    record.status = "ended"
    record.ended_at = datetime.now(timezone.utc)
    record.ended_by_id = by.id if by else None

    note = f" {stayed} client(s) had been moved to someone else meanwhile and stay there." if stayed else ""
    if away:
        await create_notification(db, user_id=away.id, title="Welcome back: your clients are back", notification_type="Leads",
                                  message=f"{back} client(s) are back with you from {cover.name if cover else 'your colleague'}.{note}")
    if cover:
        await create_notification(db, user_id=cover.id, title="Leave cover ended", notification_type="Leads",
                                  message=f"{back} client(s) went back to {away.name if away else 'your colleague'}.")
    await db.commit()
    logger.info("Leave cover %s ended (%s): %d back, %d stayed", record.id, "manual" if by else "automatic", back, stayed)
    return back, stayed


async def end_due_covers(db: AsyncSession) -> int:
    """End every active cover whose return date has come (India time). Used by the scheduler."""
    due = (await db.execute(select(RepCover).where(RepCover.status == "active", RepCover.return_date <= today_ist()))).scalars().all()
    for record in due:
        await end_cover(db, record, by=None)
    return len(due)
