"""
Leave cover: hand an away RM's clients to a colleague, and give them back (IWS call, 10 December 2026).

Used by the /covers endpoints and by the scheduler job that ends covers on their return date.

IWS answer, 14 Dec 2026: the away RM's open tasks move to the colleague with the clients; appointments move
only when ticked (the RM decides which meetings the colleague should attend). On the return date, tasks
that are still open and appointments that have not happened yet go back, if they are still with the colleague.
Google Calendar / Google Tasks entries are not moved: they stay in the away RM's Google account.
"""

import logging
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cover import RepCover, RepCoverItem, RepCoverLead
from app.models.enums import LeadStatus
from app.models.interaction import Appointment, LeadTimeline, Task
from app.models.lead import Lead
from app.models.user import User
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5, minutes=30))


def today_ist():
    return datetime.now(IST).date()


OPEN_TASK = "needsAction"
DONE_APPOINTMENT = ("completed", "cancelled")


async def open_tasks(db: AsyncSession, user_id: int) -> list[Task]:
    return list((await db.execute(select(Task).where(Task.user_id == user_id, Task.status == OPEN_TASK))).scalars())


async def appointments_during(db: AsyncSession, user_id: int, return_date) -> list[Appointment]:
    """The person's appointments from now until the return date (India time) that have not happened yet."""
    until = datetime.combine(return_date, time.min, tzinfo=IST).astimezone(timezone.utc)
    return list((await db.execute(select(Appointment).where(
        Appointment.user_id == user_id, Appointment.start_time >= datetime.now(timezone.utc),
        Appointment.start_time < until, Appointment.status.notin_(DONE_APPOINTMENT))
        .order_by(Appointment.start_time))).scalars())


def _counts(n_clients: int, n_tasks: int, n_meetings: int) -> str:
    parts = [f"{n_clients} client(s)"]
    if n_tasks:
        parts.append(f"{n_tasks} open task(s)")
    if n_meetings:
        parts.append(f"{n_meetings} meeting(s)")
    return ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]


async def start_cover(db: AsyncSession, *, away: User, cover: User, return_date, reason: str | None, by: User,
                      appointment_ids: list[int] | None = None) -> RepCover:
    """Move every client and open task of `away` to `cover`, plus the chosen appointments, and remember
    exactly what moved. Appointment ids that are not the away person's upcoming ones are ignored. Commits."""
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

    tasks = await open_tasks(db, away.id)
    for task in tasks:
        task.user_id = cover.id
        db.add(RepCoverItem(cover_id=record.id, kind="task", item_id=task.id))
    wanted = set(appointment_ids or [])
    meetings = [a for a in await appointments_during(db, away.id, return_date) if a.id in wanted]
    for appt in meetings:
        appt.user_id = cover.id
        db.add(RepCoverItem(cover_id=record.id, kind="appointment", item_id=appt.id))

    what = _counts(len(leads), len(tasks), len(meetings))
    await create_notification(db, user_id=cover.id, title="You are covering for a colleague", notification_type="Leads",
                              message=f"{away.name}'s {what} are with you until {back_on}. "
                                      f"You can see their notes and emails.")
    if by.id != away.id:
        await create_notification(db, user_id=away.id, title="Your clients are covered", notification_type="Leads",
                                  message=f"{cover.name} is looking after your {what} until {back_on}. "
                                          f"They come back to you automatically on that day.")
    if away.manager_id and away.manager_id not in (by.id, cover.id):
        await create_notification(db, user_id=away.manager_id, title="Leave cover started", notification_type="Leads",
                                  message=f"{cover.name} is covering {away.name}'s {what} until {back_on}.")
    await db.commit()
    await db.refresh(record)
    logger.info("Leave cover %s started: %s -> %s, %d leads, %d tasks, %d appointments, until %s",
                record.id, away.id, cover.id, len(leads), len(tasks), len(meetings), return_date)
    return record


async def end_cover(db: AsyncSession, record: RepCover, *, by: User | None) -> tuple[int, int, int, int]:
    """Give the clients back. A client someone has since moved to a third person stays there.
    Returns (clients given back, clients left where they are, tasks given back, meetings given back). Commits."""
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
    tasks_back, meetings_back = await _give_back_items(db, record)
    record.status = "ended"
    record.ended_at = datetime.now(timezone.utc)
    record.ended_by_id = by.id if by else None

    note = f" {stayed} client(s) had been moved to someone else meanwhile and stay there." if stayed else ""
    extra = "".join([f", {tasks_back} open task(s)" if tasks_back else "", f", {meetings_back} meeting(s)" if meetings_back else ""])
    if away:
        await create_notification(db, user_id=away.id, title="Welcome back: your clients are back", notification_type="Leads",
                                  message=f"{back} client(s){extra} are back with you from {cover.name if cover else 'your colleague'}.{note}")
    if cover:
        await create_notification(db, user_id=cover.id, title="Leave cover ended", notification_type="Leads",
                                  message=f"{back} client(s){extra} went back to {away.name if away else 'your colleague'}.")
    await db.commit()
    logger.info("Leave cover %s ended (%s): %d back, %d stayed", record.id, "manual" if by else "automatic", back, stayed)
    return back, stayed, tasks_back, meetings_back


async def _give_back_items(db: AsyncSession, record: RepCover) -> tuple[int, int]:
    """Tasks still open and appointments not yet happened go back to the away RM, if they are still with
    the colleague (one moved to someone else meanwhile stays there). Returns (tasks, appointments)."""
    ids = {"task": [], "appointment": []}
    for item in record.items:
        ids.setdefault(item.kind, []).append(item.item_id)
    tasks_back = meetings_back = 0
    if ids["task"]:
        for task in (await db.execute(select(Task).where(Task.id.in_(ids["task"])))).scalars():
            if task.user_id == record.cover_user_id and task.status == OPEN_TASK:
                task.user_id = record.away_user_id
                tasks_back += 1
    if ids["appointment"]:
        now = datetime.now(timezone.utc)
        for appt in (await db.execute(select(Appointment).where(Appointment.id.in_(ids["appointment"])))).scalars():
            start = appt.start_time if appt.start_time.tzinfo else appt.start_time.replace(tzinfo=timezone.utc)
            if appt.user_id == record.cover_user_id and start > now and appt.status not in DONE_APPOINTMENT:
                appt.user_id = record.away_user_id
                meetings_back += 1
    return tasks_back, meetings_back


async def end_due_covers(db: AsyncSession) -> int:
    """End every active cover whose return date has come (India time). Used by the scheduler."""
    due = (await db.execute(select(RepCover).where(RepCover.status == "active", RepCover.return_date <= today_ist()))).scalars().all()
    for record in due:
        await end_cover(db, record, by=None)
    return len(due)
