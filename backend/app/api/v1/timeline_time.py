"""
Time corrections on a client's Activity (client profile mock-up).

A meeting held at 4:30 pm but logged the next morning shows the wrong time. The person who logged it, or a
manager / admin / Back Office, can set when it really happened, with a reason. Nothing is overwritten: the
entry keeps its logged time (created_at), gains `occurred_at`, and every correction is appended to
`time_corrections` (was, now, reason, by, at), which the page shows as
"Time corrected by … · was … · reason: …".

Only entries a person logs about something they did can be corrected: notes and task outcomes.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.api.lead_access import ensure_can_view_lead
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.interaction import LeadTimeline
from app.models.lead import Lead
from app.models.user import User
from app.schemas.lead import LeadTimelineRead

router = APIRouter(tags=["Timeline"])

CORRECTABLE = ("note", "task_completed")
MAX_BACK = timedelta(days=30)          # how far before the logged time a correction may go
SLACK = timedelta(minutes=5)           # clocks differ a little; "now" is not "the future"


class TimeCorrection(BaseModel):
    occurred_at: datetime
    reason: str = Field(..., min_length=5, max_length=300)


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


@router.post("/leads/{lead_id}/timeline/{entry_id}/time", response_model=LeadTimelineRead)
async def correct_time(lead_id: int, entry_id: int, payload: TimeCorrection,
                       db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    lead = await db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    await ensure_can_view_lead(db, lead, current_user)

    entry = (await db.execute(select(LeadTimeline).where(
        LeadTimeline.id == entry_id, LeadTimeline.lead_id == lead_id))).scalar_one_or_none()
    if not entry:
        raise HTTPException(status_code=404, detail="Timeline entry not found")
    if entry.event_type not in CORRECTABLE:
        raise HTTPException(status_code=400, detail="Only notes and task outcomes can have their time corrected")
    if entry.user_id != current_user.id and current_user.role not in (UserRole.admin, UserRole.manager, UserRole.back_office):
        raise HTTPException(status_code=403, detail="Only the person who logged it, a manager, admin or Back Office can correct its time")

    logged = _aware(entry.created_at)
    new = _aware(payload.occurred_at).astimezone(timezone.utc)
    if new > datetime.now(timezone.utc) + SLACK:
        raise HTTPException(status_code=400, detail="The time cannot be in the future")
    if new < logged - MAX_BACK:
        raise HTTPException(status_code=400, detail="The time can be at most 30 days before it was logged")

    meta = dict(entry.event_metadata or {})
    was = meta.get("occurred_at") or logged.isoformat()
    if _aware(datetime.fromisoformat(was)) == new:
        raise HTTPException(status_code=400, detail="That is already the time on this entry")

    meta["occurred_at"] = new.isoformat()
    meta["time_corrections"] = [*meta.get("time_corrections", []), {
        "was": was, "now": new.isoformat(), "reason": payload.reason.strip(),
        "by": current_user.name, "at": datetime.now(timezone.utc).isoformat(),
    }]
    entry.event_metadata = meta          # a new dict, so the JSON column is saved
    await db.commit()
    await db.refresh(entry, ["user"])
    return LeadTimelineRead.from_orm_timeline(entry)
