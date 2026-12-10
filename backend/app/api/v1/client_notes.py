"""
Client notes endpoints (IWS meeting, 10 December 2026).

- GET /leads/{lead_id}/client-notes   anyone who can see the client
- PUT /leads/{lead_id}/client-notes   the client's own RM, Back Office and admin; a manager reads only
                                      ("Sir will rarely have any notes to put… he will just be reading them"),
                                      unless the client is the manager's own.

Every save is recorded on the client's timeline with the fields that changed. Text that looks like a PAN,
an Aadhaar number or a bank account number is refused: those are not stored until IWS compliance has
reviewed what may be kept.
"""

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.api.lead_access import ensure_can_view_lead
from app.db.session import get_db
from app.models.client_notes import FIELDS, ClientNotes
from app.models.enums import UserRole
from app.models.interaction import LeadTimeline
from app.models.lead import Lead
from app.models.user import User

router = APIRouter(tags=["Client notes"])

MAX_LEN = 500
SENSITIVE = (
    (re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.I), "a PAN"),
    (re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"), "an Aadhaar number"),
    (re.compile(r"\b\d{11,18}\b"), "a bank account number"),
)


class NotesUpdate(BaseModel):
    risk_appetite: str | None = Field(None, max_length=MAX_LEN)
    meeting_preference: str | None = Field(None, max_length=MAX_LEN)
    review_frequency: str | None = Field(None, max_length=MAX_LEN)
    avoid: str | None = Field(None, max_length=MAX_LEN)
    family: str | None = Field(None, max_length=MAX_LEN)
    contact_preference: str | None = Field(None, max_length=MAX_LEN)
    other: str | None = Field(None, max_length=MAX_LEN)


def can_edit_notes(lead: Lead, user: User) -> bool:
    return lead.assigned_rep_id == user.id or user.role in (UserRole.admin, UserRole.back_office)


async def _lead(db: AsyncSession, lead_id: int, user: User) -> Lead:
    lead = await db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    await ensure_can_view_lead(db, lead, user)
    return lead


async def _body(db: AsyncSession, lead: Lead, notes: ClientNotes | None, user: User) -> dict:
    who = await db.get(User, notes.updated_by_id) if notes and notes.updated_by_id else None
    updated = notes.updated_at if notes else None
    if updated is not None and updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    return {
        "lead_id": lead.id,
        "fields": [{"key": k, "label": label, "value": getattr(notes, k) if notes else None} for k, label in FIELDS],
        "updated_at": updated.isoformat() if updated else None,
        "updated_by_name": who.name if who else None,
        "can_edit": can_edit_notes(lead, user),
    }


@router.get("/leads/{lead_id}/client-notes")
async def get_client_notes(lead_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    lead = await _lead(db, lead_id, current_user)
    return await _body(db, lead, await db.get(ClientNotes, lead.id), current_user)


@router.put("/leads/{lead_id}/client-notes")
async def save_client_notes(lead_id: int, payload: NotesUpdate, db: AsyncSession = Depends(get_db),
                            current_user: User = Depends(get_current_user)):
    lead = await _lead(db, lead_id, current_user)
    if not can_edit_notes(lead, current_user):
        raise HTTPException(status_code=403, detail="Only the client's RM, Back Office or admin can edit client notes")

    new = {k: ((getattr(payload, k) or "").strip() or None) for k, _ in FIELDS}
    for key, label in FIELDS:
        for pattern, what in SENSITIVE:
            if new[key] and pattern.search(new[key]):
                raise HTTPException(status_code=400, detail=(
                    f'"{label}" looks like it contains {what}. Identity and bank details are not kept in client '
                    f"notes until IWS compliance has reviewed it; please remove it."))

    notes = await db.get(ClientNotes, lead.id)
    changed = [label for key, label in FIELDS if (getattr(notes, key) if notes else None) != new[key]]
    if not changed:                                     # nothing to save, nothing to log
        return await _body(db, lead, notes, current_user)

    if notes is None:
        notes = ClientNotes(lead_id=lead.id)
        db.add(notes)
    for key, value in new.items():
        setattr(notes, key, value)
    notes.updated_at = datetime.now(timezone.utc)
    notes.updated_by_id = current_user.id
    db.add(LeadTimeline(lead_id=lead.id, user_id=current_user.id, event_type="client_notes_updated",
                        event_metadata={"changed": changed, "updated_by": current_user.name}))
    await db.commit()
    return await _body(db, lead, notes, current_user)
