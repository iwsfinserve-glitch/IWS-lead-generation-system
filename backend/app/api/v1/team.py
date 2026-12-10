"""
Team dashboard for managers (IWS meeting, 10 December 2026).

The manager's first question each week: "has everyone in my team got enough work, and is anyone being
neglected?" These endpoints answer it without opening the Lead Database:

- GET /team/overview?start=YYYY-MM-DD
      Each team member's 7 days from `start` (appointments and tasks per day), overdue tasks, number of
      clients and how many have not been met in 6 months.
- GET /team/members/{id}/week?start=YYYY-MM-DD
      One member's 7 days: appointments and tasks per day, plus their overdue tasks.
- GET /team/members/{id}/clients?skip&limit&not_met_only
      One member's clients with when each was last met and last contacted, longest-not-met first.

Who may look: a manager sees the users who report to them (users.manager_id); admin and Back Office see
every executive. Executives cannot use these endpoints.

Definitions
- Last met: the latest appointment with the client that has already started (booked by anyone).
- Last contacted: the latest of a note, email, WhatsApp message or appointment booked on the client, the
  client's "last contact" date, or the last meeting.
- Not met in 6 months: never met, or last met more than 182 days ago.
- Called, not met: the client called (logged on the client page) and nobody has met them within 2 days.
- Days are counted in Indian time (UTC+5:30), the business's day.

Activity (IWS call, 10 Dec 2026: "are the RMs actually sending emails and WhatsApp?")
- Emails sent from the CRM (not the automatic appointment confirmations), WhatsApp messages sent from the
  RM's linked phone (outbound only), notes written and meetings held, over the chosen 7 days if they are in
  the past, otherwise over the last 7 days. Only work done through the CRM can be counted.
- Last active: the latest of any of those, or a status change on a client.
"""

from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models.enums import LeadStatus, UserRole
from app.models.interaction import Appointment, LeadTimeline, Task
from app.models.lead import Lead
from app.models.user import User
from app.models.whatsapp_message import MessageDirection, WhatsAppMessage
from app.models.cover import RepCover
from app.models.client_call import ClientCall
from app.services.client_calls import MEET_WITHIN, call_rows, unmet_condition

router = APIRouter(prefix="/team", tags=["Team dashboard"])

IST = timezone(timedelta(hours=5, minutes=30))
DAYS = 7
NOT_MET_DAYS = 182
CONTACT_EVENTS = ("note", "email_sent", "whatsapp_message", "appointment_booked", "client_called")


# ── Who may see whom ────────────────────────────────────────────────────────

def _can_watch_team(user: User) -> bool:
    return user.role in (UserRole.manager, UserRole.admin, UserRole.back_office)


async def _team_members(db: AsyncSession, user: User) -> list[User]:
    if not _can_watch_team(user):
        raise HTTPException(status_code=403, detail="Only managers, Back Office and admin have a team dashboard")
    q = select(User)
    if user.role == UserRole.manager:
        q = q.where(User.manager_id == user.id)
    else:
        q = q.where(User.role == UserRole.sales_rep)
    return list((await db.execute(q.order_by(User.name))).scalars())


async def _member(db: AsyncSession, user: User, member_id: int) -> User:
    if not _can_watch_team(user):
        raise HTTPException(status_code=403, detail="Only managers, Back Office and admin have a team dashboard")
    member = (await db.execute(select(User).where(User.id == member_id))).scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=404, detail="User not found")
    if user.role == UserRole.manager and member.manager_id != user.id:
        raise HTTPException(status_code=403, detail="This person is not in your team")
    return member


# ── Dates ───────────────────────────────────────────────────────────────────

def _window(start: date | None) -> tuple[date, datetime, datetime]:
    """The 7 days from `start` (default: today in India), as a date and as UTC instants [from, to)."""
    first = start or datetime.now(IST).date()
    begin = datetime.combine(first, time.min, tzinfo=IST)
    return first, begin.astimezone(timezone.utc), (begin + timedelta(days=DAYS)).astimezone(timezone.utc)


def _ist_day(moment: datetime) -> date:
    if moment.tzinfo is None:          # SQLite (tests, local demo) hands back naive UTC
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(IST).date()


def _today() -> date:
    return datetime.now(IST).date()


# ── Activity: is the person actually working? ───────────────────────────────

def _activity_window(first: date) -> tuple[date, date]:
    """The chosen 7 days if they are over; otherwise the last 7 days up to today."""
    today = _today()
    if first + timedelta(days=DAYS - 1) < today:
        return first, first + timedelta(days=DAYS - 1)
    return today - timedelta(days=DAYS - 1), today


async def _activity(db: AsyncSession, ids: list[int], first: date) -> tuple[date, date, dict[int, dict]]:
    a_from, a_to = _activity_window(first)
    t0 = datetime.combine(a_from, time.min, tzinfo=IST).astimezone(timezone.utc)
    t1 = datetime.combine(a_to + timedelta(days=1), time.min, tzinfo=IST).astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    out = {i: {"emails": 0, "whatsapp_sent": 0, "notes": 0, "meetings_held": 0, "last_active": None} for i in ids}
    if not ids:
        return a_from, a_to, out

    def seen(uid, moment):
        if moment is None:
            return
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        if out[uid]["last_active"] is None or moment > out[uid]["last_active"]:
            out[uid]["last_active"] = moment

    rows = (await db.execute(select(LeadTimeline.user_id, LeadTimeline.event_type, LeadTimeline.event_metadata)
                             .where(LeadTimeline.user_id.in_(ids), LeadTimeline.event_type.in_(("email_sent", "note")),
                                    LeadTimeline.created_at >= t0, LeadTimeline.created_at < t1))).all()
    for uid, etype, meta in rows:
        if etype == "note":
            out[uid]["notes"] += 1
        elif not (meta or {}).get("appointment_id"):      # automatic appointment confirmations are not the RM's work
            out[uid]["emails"] += 1

    for uid, n in (await db.execute(select(WhatsAppMessage.user_id, func.count(WhatsAppMessage.id)).where(
            WhatsAppMessage.user_id.in_(ids), WhatsAppMessage.direction == MessageDirection.outbound,
            WhatsAppMessage.timestamp >= t0, WhatsAppMessage.timestamp < t1).group_by(WhatsAppMessage.user_id))).all():
        out[uid]["whatsapp_sent"] = n

    for uid, n in (await db.execute(select(Appointment.user_id, func.count(Appointment.id)).where(
            Appointment.user_id.in_(ids), Appointment.start_time >= t0, Appointment.start_time < t1,
            Appointment.start_time <= now, Appointment.status != "cancelled").group_by(Appointment.user_id))).all():
        out[uid]["meetings_held"] = n

    # Last active, over all time
    for uid, m in (await db.execute(select(LeadTimeline.user_id, func.max(LeadTimeline.created_at)).where(
            LeadTimeline.user_id.in_(ids),
            LeadTimeline.event_type.in_(("email_sent", "note", "status_change", "appointment_booked")))
            .group_by(LeadTimeline.user_id))).all():
        seen(uid, m)
    for uid, m in (await db.execute(select(WhatsAppMessage.user_id, func.max(WhatsAppMessage.timestamp)).where(
            WhatsAppMessage.user_id.in_(ids), WhatsAppMessage.direction == MessageDirection.outbound)
            .group_by(WhatsAppMessage.user_id))).all():
        seen(uid, m)
    for uid, m in (await db.execute(select(Appointment.user_id, func.max(Appointment.start_time)).where(
            Appointment.user_id.in_(ids), Appointment.start_time <= now, Appointment.status != "cancelled")
            .group_by(Appointment.user_id))).all():
        seen(uid, m)

    for v in out.values():
        v["last_active"] = v["last_active"].isoformat() if v["last_active"] else None
    return a_from, a_to, out


# ── Client contact facts ────────────────────────────────────────────────────

def _client_facts(now: datetime):
    """Per lead: last met (latest started appointment) and last logged contact (timeline)."""
    met = (select(Appointment.lead_id.label("lead_id"), func.max(Appointment.start_time).label("last_met"))
           .where(Appointment.start_time <= now).group_by(Appointment.lead_id).subquery())
    contact = (select(LeadTimeline.lead_id.label("lead_id"), func.max(LeadTimeline.created_at).label("last_logged"))
               .where(LeadTimeline.event_type.in_(CONTACT_EVENTS)).group_by(LeadTimeline.lead_id).subquery())
    return met, contact


def _owned_clients(member_id: int):
    return and_(Lead.assigned_rep_id == member_id, Lead.status != LeadStatus.unassigned)


# ── Endpoints ───────────────────────────────────────────────────────────────

@router.get("/overview")
async def team_overview(
    start: date | None = Query(None, description="First day of the 7-day window (default: today)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    members = await _team_members(db, current_user)
    first, t0, t1 = _window(start)
    ids = [m.id for m in members]
    now = datetime.now(timezone.utc)
    six_months_ago = now - timedelta(days=NOT_MET_DAYS)
    per = {m.id: {"appointments": [0] * DAYS, "tasks": [0] * DAYS, "overdue_tasks": 0, "clients": 0, "not_met_6_months": 0,
                    "called_not_met": 0}
           for m in members}

    if ids:
        appts = (await db.execute(select(Appointment.user_id, Appointment.start_time)
                                  .where(Appointment.user_id.in_(ids), Appointment.start_time >= t0, Appointment.start_time < t1))).all()
        for uid, start_time in appts:
            per[uid]["appointments"][(_ist_day(start_time) - first).days] += 1

        tasks = (await db.execute(select(Task.user_id, Task.due).where(
            Task.user_id.in_(ids), Task.status == "needsAction", Task.due >= first, Task.due < first + timedelta(days=DAYS)))).all()
        for uid, due in tasks:
            per[uid]["tasks"][(due - first).days] += 1

        for uid, n in (await db.execute(select(Task.user_id, func.count(Task.id)).where(
                Task.user_id.in_(ids), Task.status == "needsAction", Task.due < _today()).group_by(Task.user_id))).all():
            per[uid]["overdue_tasks"] = n

        met, _ = _client_facts(now)
        not_met = case((or_(met.c.last_met.is_(None), met.c.last_met < six_months_ago), 1), else_=0)
        rows = (await db.execute(
            select(Lead.assigned_rep_id, func.count(Lead.id), func.sum(not_met))
            .outerjoin(met, met.c.lead_id == Lead.id)
            .where(Lead.assigned_rep_id.in_(ids), Lead.status != LeadStatus.unassigned)
            .group_by(Lead.assigned_rep_id))).all()
        for uid, total, stale in rows:
            per[uid]["clients"] = total
            per[uid]["not_met_6_months"] = int(stale or 0)

        for uid, n in (await db.execute(select(Lead.assigned_rep_id, func.count(ClientCall.id))
                                        .join(ClientCall, ClientCall.lead_id == Lead.id)
                                        .where(Lead.assigned_rep_id.in_(ids), unmet_condition(now),
                                               ClientCall.called_at <= now - MEET_WITHIN)
                                        .group_by(Lead.assigned_rep_id))).all():
            per[uid]["called_not_met"] = n

    a_from, a_to, activity = await _activity(db, ids, first)
    cover = {i: {"away_until": None, "covered_by": None, "covering_for": []} for i in ids}
    if ids:
        names = {m.id: m.name for m in members}
        active = (await db.execute(select(RepCover).where(RepCover.status == "active", or_(
            RepCover.away_user_id.in_(ids), RepCover.cover_user_id.in_(ids))))).scalars().all()
        missing = {i for c in active for i in (c.away_user_id, c.cover_user_id)} - names.keys()
        if missing:
            names.update(dict((await db.execute(select(User.id, User.name).where(User.id.in_(missing)))).all()))
        for c in active:
            if c.away_user_id in cover:
                cover[c.away_user_id].update(away_until=c.return_date.isoformat(), covered_by=names.get(c.cover_user_id))
            if c.cover_user_id in cover:
                cover[c.cover_user_id]["covering_for"].append(
                    {"name": names.get(c.away_user_id), "until": c.return_date.isoformat()})
    days = [(first + timedelta(days=i)).isoformat() for i in range(DAYS)]
    return {
        "start": first.isoformat(), "days": days,
        "activity_from": a_from.isoformat(), "activity_to": a_to.isoformat(),
        "members": [{
            "id": m.id, "name": m.name, "role": m.role.value,
            **per[m.id],
            "activity": activity[m.id],
            **cover[m.id],
            "week_appointments": sum(per[m.id]["appointments"]),
            "week_tasks": sum(per[m.id]["tasks"]),
            "free_days": sum(1 for a, t in zip(per[m.id]["appointments"], per[m.id]["tasks"]) if a + t == 0),
        } for m in members],
    }


@router.get("/members/{member_id}/week")
async def member_week(
    member_id: int,
    start: date | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    member = await _member(db, current_user, member_id)
    first, t0, t1 = _window(start)
    days = {first + timedelta(days=i): {"date": (first + timedelta(days=i)).isoformat(), "appointments": [], "tasks": []}
            for i in range(DAYS)}

    appts = (await db.execute(select(Appointment, Lead.name).outerjoin(Lead, Lead.id == Appointment.lead_id)
                              .where(Appointment.user_id == member.id, Appointment.start_time >= t0, Appointment.start_time < t1)
                              .order_by(Appointment.start_time))).all()
    for a, lead_name in appts:
        days[_ist_day(a.start_time)]["appointments"].append({
            "id": a.id, "title": a.title, "lead_id": a.lead_id, "lead_name": lead_name,
            "start_time": a.start_time.isoformat(), "end_time": a.end_time.isoformat(),
            "mode": a.mode.value if a.mode else None, "status": a.status,
        })

    def task_row(t: Task, lead_name: str | None) -> dict:
        return {"id": t.id, "title": t.title, "priority": t.priority, "due": t.due.isoformat() if t.due else None,
                "lead_id": t.lead_id, "lead_name": lead_name, "assigned_by_me": t.assigned_by == current_user.id}

    rank = case({"high": 0, "medium": 1, "low": 2}, value=Task.priority, else_=1)
    tasks = (await db.execute(select(Task, Lead.name).outerjoin(Lead, Lead.id == Task.lead_id).where(
        Task.user_id == member.id, Task.status == "needsAction", Task.due >= first, Task.due < first + timedelta(days=DAYS))
        .order_by(Task.due, rank))).all()
    for t, lead_name in tasks:
        days[t.due]["tasks"].append(task_row(t, lead_name))

    overdue = (await db.execute(select(Task, Lead.name).outerjoin(Lead, Lead.id == Task.lead_id).where(
        Task.user_id == member.id, Task.status == "needsAction", Task.due < _today()).order_by(Task.due, rank))).all()
    undated = (await db.execute(select(func.count(Task.id)).where(
        Task.user_id == member.id, Task.status == "needsAction", Task.due.is_(None)))).scalar_one()

    a_from, a_to, activity = await _activity(db, [member.id], first)
    return {
        "member": {"id": member.id, "name": member.name, "role": member.role.value},
        "start": first.isoformat(),
        "activity_from": a_from.isoformat(), "activity_to": a_to.isoformat(), "activity": activity[member.id],
        "days": list(days.values()),
        "overdue_tasks": [task_row(t, n) for t, n in overdue],
        "tasks_without_date": undated,
        # clients who called and are still waiting for a meeting (overdue first)
        "calls_waiting": sorted(
            await call_rows(db, Lead.assigned_rep_id == member.id, unmet_condition(datetime.now(timezone.utc))),
            key=lambda c: (c["state"] != "overdue", c["called_at"])),
    }


@router.get("/members/{member_id}/clients")
async def member_clients(
    member_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    not_met_only: bool = False,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The member's clients, longest-not-met first (never met first of all)."""
    member = await _member(db, current_user, member_id)
    now = datetime.now(timezone.utc)
    six_months_ago = now - timedelta(days=NOT_MET_DAYS)
    met, contact = _client_facts(now)
    stale = or_(met.c.last_met.is_(None), met.c.last_met < six_months_ago)

    base = (select(Lead, met.c.last_met, contact.c.last_logged)
            .outerjoin(met, met.c.lead_id == Lead.id).outerjoin(contact, contact.c.lead_id == Lead.id)
            .where(_owned_clients(member.id)))
    if not_met_only:
        base = base.where(stale)
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    not_met_total = (await db.execute(select(func.count()).select_from(
        select(Lead.id).outerjoin(met, met.c.lead_id == Lead.id).where(_owned_clients(member.id), stale).subquery()))).scalar_one()

    rows = (await db.execute(base.order_by(case((met.c.last_met.is_(None), 0), else_=1), met.c.last_met.asc(), Lead.name)
                             .offset(skip).limit(limit))).all()

    def as_utc(d):
        return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d

    items = []
    for lead, last_met, last_logged in rows:
        last_met, last_logged = as_utc(last_met), as_utc(last_logged)
        candidates = [d for d in (last_met, last_logged) if d is not None]
        if lead.last_contact:
            candidates.append(datetime.combine(lead.last_contact, time.min, tzinfo=IST))
        last_contact = max(candidates) if candidates else None
        items.append({
            "lead_id": lead.id, "name": lead.name, "status": lead.status.value,
            "last_met": last_met.isoformat() if last_met else None,
            "last_contact": last_contact.isoformat() if last_contact else None,
            "not_met_6_months": last_met is None or last_met < six_months_ago,
        })
    return {"member": {"id": member.id, "name": member.name}, "items": items, "total": total,
            "not_met_6_months": not_met_total, "skip": skip, "limit": limit}
