"""
Client calls (IWS meeting, 10 December 2026): log that a client got in touch, and flag it if they are not
met within 2 days. See app/services/client_calls.py for the rules.

- GET  /leads/{lead_id}/calls          calls from this client, newest first, with their state
- POST /leads/{lead_id}/calls          log a call (anyone who can see the client)
- POST /client-calls/{call_id}/close   close without a meeting; a reason is required and kept
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.api.lead_access import ensure_can_view_lead
from app.db.session import get_db
from app.models.client_call import ClientCall
from app.models.interaction import LeadTimeline
from app.models.lead import Lead
from app.models.user import User
from app.services.client_calls import call_rows

router = APIRouter(tags=["Client calls"])


class CallCreate(BaseModel):
    note: str | None = Field(None, max_length=500)
    called_at: datetime | None = Field(None, description="When the client called (default: now). Up to 30 days back.")


class CallClose(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500)


async def _lead(db: AsyncSession, lead_id: int, user: User) -> Lead:
    lead = await db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    await ensure_can_view_lead(db, lead, user)
    return lead


@router.get("/leads/{lead_id}/calls")
async def list_calls(lead_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    await _lead(db, lead_id, current_user)
    return await call_rows(db, ClientCall.lead_id == lead_id, limit=50)


@router.post("/leads/{lead_id}/calls", status_code=201)
async def log_call(lead_id: int, payload: CallCreate, db: AsyncSession = Depends(get_db),
                   current_user: User = Depends(get_current_user)):
    lead = await _lead(db, lead_id, current_user)
    now = datetime.now(timezone.utc)
    when = payload.called_at or now
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    if when > now + timedelta(minutes=5) or when < now - timedelta(days=30):
        raise HTTPException(status_code=400, detail="The call time must be within the last 30 days")
    note = (payload.note or "").strip() or None
    call = ClientCall(lead_id=lead.id, logged_by_id=current_user.id, called_at=when, note=note)
    db.add(call)
    db.add(LeadTimeline(lead_id=lead.id, user_id=current_user.id, event_type="client_called",
                        event_metadata={"note": note or "", "logged_by": current_user.name, "called_at": when.isoformat()}))
    await db.commit()
    return (await call_rows(db, ClientCall.id == call.id))[0]


@router.post("/client-calls/{call_id}/close")
async def close_call(call_id: int, payload: CallClose, db: AsyncSession = Depends(get_db),
                     current_user: User = Depends(get_current_user)):
    call = await db.get(ClientCall, call_id)
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")
    lead = await _lead(db, call.lead_id, current_user)
    if call.closed_at:
        raise HTTPException(status_code=400, detail="This call is already closed")
    call.closed_at = datetime.now(timezone.utc)
    call.closed_by_id = current_user.id
    call.closed_reason = payload.reason.strip()
    db.add(LeadTimeline(lead_id=lead.id, user_id=current_user.id, event_type="client_call_closed",
                        event_metadata={"reason": call.closed_reason, "closed_by": current_user.name}))
    await db.commit()
    return (await call_rows(db, ClientCall.id == call.id))[0]
