"""
"Client called, not met" (IWS meeting, 10 December 2026).

A call is
- met       once an appointment with that client (booked by anyone) has started after the call;
- closed    if someone closed it without a meeting, with a reason;
- overdue   if neither happened within MEET_WITHIN of the call;
- waiting   otherwise.
The overdue ones are flagged on the team dashboard and, once, notified to the RM and their manager.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.client_call import ClientCall
from app.models.interaction import Appointment
from app.models.lead import Lead
from app.models.user import User
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)
MEET_WITHIN = timedelta(days=2)


def _utc(d):
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def _met_at(now):
    """Earliest meeting with the client that started after the call and has already started."""
    return (select(func.min(Appointment.start_time)).where(
        Appointment.lead_id == ClientCall.lead_id, Appointment.start_time >= ClientCall.called_at,
        Appointment.start_time <= now).correlate(ClientCall).scalar_subquery())


def _next_booked(now):
    """The next meeting booked with the client after the call, still to come."""
    return (select(func.min(Appointment.start_time)).where(
        Appointment.lead_id == ClientCall.lead_id, Appointment.start_time >= ClientCall.called_at,
        Appointment.start_time > now).correlate(ClientCall).scalar_subquery())


def unmet_condition(now):
    """Open calls (not closed) with no meeting since."""
    return and_(ClientCall.closed_at.is_(None), _met_at(now).is_(None))


async def call_rows(db: AsyncSession, *conditions, limit: int | None = None) -> list[dict]:
    now = datetime.now(timezone.utc)
    met_at, booked = _met_at(now).label("met_at"), _next_booked(now).label("next_booked")
    q = (select(ClientCall, Lead.name, Lead.assigned_rep_id, met_at, booked)
         .join(Lead, Lead.id == ClientCall.lead_id).where(*conditions).order_by(ClientCall.called_at.desc()))
    if limit:
        q = q.limit(limit)
    rows = (await db.execute(q)).all()
    ids = {i for c, *_ in rows for i in (c.logged_by_id, c.closed_by_id) if i}
    names = dict((await db.execute(select(User.id, User.name).where(User.id.in_(ids)))).all()) if ids else {}
    out = []
    for c, lead_name, rep_id, met, nxt in rows:
        called, met, nxt = _utc(c.called_at), _utc(met), _utc(nxt)
        if c.closed_at:
            state = "closed"
        elif met:
            state = "met"
        elif now - called > MEET_WITHIN:
            state = "overdue"
        else:
            state = "waiting"
        out.append({
            "id": c.id, "lead_id": c.lead_id, "lead_name": lead_name, "assigned_rep_id": rep_id,
            "called_at": called.isoformat(), "note": c.note, "logged_by_name": names.get(c.logged_by_id),
            "state": state, "met_at": met.isoformat() if met else None,
            "next_booked": nxt.isoformat() if nxt else None,
            "days_waiting": max(0, (now - called).days) if state in ("waiting", "overdue") else None,
            "closed_reason": c.closed_reason, "closed_by_name": names.get(c.closed_by_id),
            "closed_at": _utc(c.closed_at).isoformat() if c.closed_at else None,
        })
    return out


async def alert_overdue_calls(db: AsyncSession) -> int:
    """Tell the RM and their manager, once, about each client who called and was not met in time."""
    now = datetime.now(timezone.utc)
    rows = (await db.execute(select(ClientCall, Lead).join(Lead, Lead.id == ClientCall.lead_id).where(
        unmet_condition(now), ClientCall.called_at <= now - MEET_WITHIN, ClientCall.alerted_at.is_(None)))).all()
    for call, lead in rows:
        call.alerted_at = now
        rep = await db.get(User, lead.assigned_rep_id) if lead.assigned_rep_id else None
        since = _utc(call.called_at).astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b").lstrip("0")
        if rep:
            await create_notification(db, user_id=rep.id, title="Client waiting for a meeting", notification_type="client_call_overdue",
                                      message=f'"{lead.name}" called on {since} and has not been met yet.',
                                      link_type="lead", link_id=lead.id)
        if rep and rep.manager_id:
            await create_notification(db, user_id=rep.manager_id, title="Client called, not met", notification_type="client_call_overdue",
                                      message=f'"{lead.name}" called on {since}; {rep.name} has not met them yet.',
                                      link_type="lead", link_id=lead.id)
    if rows:
        await db.commit()
        logger.info("Client calls: %d overdue call(s) notified", len(rows))
    return len(rows)
