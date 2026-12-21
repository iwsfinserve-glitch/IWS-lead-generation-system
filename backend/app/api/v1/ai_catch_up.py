"""
AI catch-up summary (IWS mock-up item; Gemini confirmed by IWS on 14 Dec 2026).

- POST /leads/{lead_id}/ai/catch-up   make a new summary (anyone who can open the client)
- GET  /leads/{lead_id}/ai/catch-up   the latest one, or 404 if none yet

Built only from what the CRM already holds: the client's status, lasting client notes, open tasks,
upcoming meetings and the latest 40 history entries. Phone number, email and address are not sent.
With nothing recorded at all, no AI call is made and a plain "nothing yet" answer comes back.
"""

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.client import AIClient, get_ai_client
from app.ai.config import ai_settings
from app.ai.exceptions import AIServiceError, friendly_ai_error
from app.ai.features.catch_up import CatchUpFeature
from app.api.dependencies import get_current_user
from app.api.helpers import get_lead_or_404
from app.api.lead_access import ensure_can_view_lead
from app.db.session import get_db
from app.models.ai_insight import LeadAIInsight
from app.models.client_notes import FIELDS, ClientNotes
from app.models.interaction import Appointment, Task
from app.models.lead import Lead
from app.models.user import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/leads", tags=["AI Insights"])

IST = timezone(timedelta(hours=5, minutes=30))
HISTORY_LIMIT = 40
INSIGHT_TYPE = "catch_up"


class CatchUpRead(BaseModel):
    has_sufficient_data: bool
    summary: str
    last_contact: str
    open_items: list[str]
    next_step: str
    generated_at: datetime | None = None
    model_used: str | None = None


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _when(ts) -> str:
    if isinstance(ts, str):
        try:
            ts = datetime.fromisoformat(ts)
        except ValueError:
            return ts
    return _aware(ts).astimezone(IST).strftime("%d %b %Y, %I:%M %p").lstrip("0")


def _short(text, n=200) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def describe(event_type: str, meta: dict) -> str | None:
    """One plain line per history entry; None for entries that say nothing useful."""
    m = meta or {}
    if event_type == "note":
        return f"Note: {_short(m.get('note'))}"
    if event_type == "task_completed":
        kind = (m.get("outcome_type") or "").capitalize()
        what = f"{kind + ': ' if kind else ''}{_short(m.get('outcome'))}" if m.get("outcome") else "no note"
        return f"Task done \"{_short(m.get('title'), 80)}\" ({what})"
    if event_type == "task_cancelled":
        return f"Task cancelled \"{_short(m.get('title'), 80)}\": {_short(m.get('reason'))}"
    if event_type == "client_called":
        return f"Client called us: {_short(m.get('note')) or 'no note'}"
    if event_type == "client_call_closed":
        return f"Client call followed up: {_short(m.get('reason'))}"
    if event_type == "status_change":
        return f"Status changed from {m.get('old_status')} to {m.get('new_status')}"
    if event_type == "appointment_booked":
        return f"Meeting booked: {_short(m.get('title'), 80)} for {_when(m['start_time']) if m.get('start_time') else 'a date'}"
    if event_type == "appointment_cancelled":
        return f"Meeting cancelled: {_short(m.get('title'), 80)}"
    if event_type == "email_sent":
        return None if m.get("appointment_id") else f"Email sent: {_short(m.get('subject'), 120)}"
    if event_type == "lead_transferred":
        return f"Handed to {m.get('assigned_to')}: {_short(m.get('reason'), 120)}"
    if event_type == "client_notes_updated":
        return f"Client notes updated ({', '.join(m.get('changed') or [])})"
    if event_type == "whatsapp_message":
        return "WhatsApp message (from before WhatsApp was removed)"
    if event_type == "lead_created":
        return "Added to the CRM"
    return None


async def build_context(db: AsyncSession, lead: Lead) -> tuple[dict, bool]:
    """(context for the prompt, whether there is anything to summarise)."""
    since = _when(lead.created_at).split(",")[0] if lead.created_at else "unknown"
    client = (f"{lead.name}; status: {lead.status.value if lead.status else 'unknown'}; "
              f"profession: {lead.profession or 'not recorded'}; "
              f"source: {lead.source.name if lead.source else 'not recorded'}"
              f"{' (' + lead.source_detail + ')' if lead.source_detail else ''}; "
              f"RM: {lead.assigned_rep.name if lead.assigned_rep else 'none'}; in the CRM since {since}")

    notes = []
    row = await db.get(ClientNotes, lead.id)
    if row:
        notes = [f"{label}: {_short(getattr(row, key), 300)}" for key, label in FIELDS if getattr(row, key)]

    tasks = [f"{t.title}" + (f" (due {t.due.strftime('%d %b %Y').lstrip('0')})" if t.due else "") + f", {t.priority} priority"
             for t in (await db.execute(select(Task).where(Task.lead_id == lead.id, Task.status == "needsAction")
                                        .order_by(Task.due.is_(None), Task.due))).scalars()]

    now = datetime.now(timezone.utc)
    meetings = [f"{_when(a.start_time)}: {a.title}" for a in sorted(lead.appointments or [], key=lambda a: _aware(a.start_time))
                if _aware(a.start_time) >= now and a.status not in ("completed", "cancelled")]

    def happened(e):
        occurred = (e.event_metadata or {}).get("occurred_at")
        if occurred:
            try:
                return _aware(datetime.fromisoformat(occurred))
            except ValueError:
                pass
        return _aware(e.created_at)

    history = []
    for e in sorted(lead.timeline or [], key=happened, reverse=True):
        line = describe(e.event_type, e.event_metadata or {})
        if line:
            history.append(f"{_when(happened(e))}: {line}")
        if len(history) >= HISTORY_LIMIT:
            break

    meaningful = [h for h in history if not h.endswith("Added to the CRM")]
    has_data = bool(meaningful or notes or tasks or meetings)
    return {"client": client, "notes": notes, "tasks": tasks, "meetings": meetings, "history": history}, has_data


async def _lead(lead_id: int, db: AsyncSession, user: User) -> Lead:
    lead = await get_lead_or_404(lead_id, db, options=(selectinload(Lead.timeline), selectinload(Lead.appointments),
                                                         selectinload(Lead.source), selectinload(Lead.assigned_rep)))
    await ensure_can_view_lead(db, lead, user)
    return lead


def _read(insight: LeadAIInsight) -> CatchUpRead:
    return CatchUpRead(has_sufficient_data=True, **insight.payload,
                       generated_at=insight.generated_at, model_used=insight.model_used)


@router.post("/{lead_id}/ai/catch-up", response_model=CatchUpRead, summary="Make an AI catch-up summary of a client")
async def make_catch_up(lead_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user),
                        ai_client: AIClient = Depends(get_ai_client)):
    lead = await _lead(lead_id, db, current_user)
    context, has_data = await build_context(db, lead)
    if not has_data:
        return CatchUpRead(has_sufficient_data=False, summary="Nothing has been recorded for this client yet.",
                           last_contact="No contact recorded", open_items=[],
                           next_step="Make the first contact and add a note about it.")
    try:
        result = await CatchUpFeature(client=ai_client).run(context, entity_id=lead_id)
    except AIServiceError as exc:
        logger.warning("AI catch-up unavailable for lead_id=%d: %s", lead_id, exc)
        raise HTTPException(status_code=503, detail=friendly_ai_error(exc))

    insight = LeadAIInsight(lead_id=lead_id, insight_type=INSIGHT_TYPE, payload=result.model_dump(), score=None,
                            confidence=None, model_used=ai_settings.AI_MODEL_NAME, generated_at=datetime.now(timezone.utc))
    db.add(insight)
    await db.commit()
    await db.refresh(insight)
    return _read(insight)


@router.get("/{lead_id}/ai/catch-up", response_model=CatchUpRead, summary="Latest AI catch-up summary of a client")
async def get_catch_up(lead_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    await _lead(lead_id, db, current_user)
    insight = (await db.execute(select(LeadAIInsight).where(LeadAIInsight.lead_id == lead_id,
                                                            LeadAIInsight.insight_type == INSIGHT_TYPE)
                                .order_by(desc(LeadAIInsight.generated_at)).limit(1))).scalar_one_or_none()
    if not insight:
        raise HTTPException(status_code=404, detail="No catch-up summary yet")
    return _read(insight)
