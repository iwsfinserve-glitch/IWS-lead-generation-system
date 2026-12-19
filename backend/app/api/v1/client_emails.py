"""
Client email history (Gmail) on the client page. See app/models/client_email.py and app/services/gmail_history.py.

GET  /leads/{id}/client-emails         the stored list (anyone who can open the client)
POST /leads/{id}/client-emails/fetch   fetch new ones from the Gmail I connected (e.g. fin@), then return the list

Off until the server setting GMAIL_READ_ENABLED is on (IWS's Google sign-in must be "Internal" first).
"""

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.api.lead_access import ensure_can_view_lead
from app.core.config import settings
from app.db.session import get_db
from app.models.client_email import ClientEmail
from app.models.lead import Lead
from app.models.user import User
from app.services.gmail_history import GmailNotConnected, GmailPermissionMissing, sync_client_emails

router = APIRouter(tags=["Client emails"])
LIST_LIMIT = 100


async def _lead(db: AsyncSession, lead_id: int, user: User) -> Lead:
    lead = await db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    await ensure_can_view_lead(db, lead, user)
    return lead


async def _listing(db: AsyncSession, lead: Lead, user: User) -> dict:
    rows = (await db.execute(select(ClientEmail).where(ClientEmail.lead_id == lead.id)
                             .order_by(ClientEmail.sent_at.desc()).limit(LIST_LIMIT))).scalars().all()
    fetcher_ids = {r.mailbox_user_id for r in rows if r.mailbox_user_id}
    names = dict((await db.execute(select(User.id, User.name).where(User.id.in_(fetcher_ids))))
                 .all()) if fetcher_ids else {}
    return {
        "enabled": settings.GMAIL_READ_ENABLED,
        "google_connected": user.google_refresh_token is not None,
        "client_has_email": bool(lead.email),
        "items": [{
            "id": r.id, "direction": r.direction, "from": r.from_addr, "to": r.to_addr,
            "subject": r.subject, "snippet": r.snippet, "sent_at": r.sent_at.isoformat(),
            "mailbox": r.mailbox_address, "fetched_by": names.get(r.mailbox_user_id),
            # Opens the email in that mailbox. Gmail itself only lets in people signed in to it, so the
            # link is safe to show to everyone (a shared fin@ is used by several staff).
            "open_url": f"https://mail.google.com/mail/u/?authuser={quote(r.mailbox_address)}#all/{r.thread_id}"
                        if r.thread_id else None,
        } for r in rows],
    }


@router.get("/leads/{lead_id}/client-emails")
async def list_client_emails(lead_id: int, db: AsyncSession = Depends(get_db),
                             current_user: User = Depends(get_current_user)):
    return await _listing(db, await _lead(db, lead_id, current_user), current_user)


@router.post("/leads/{lead_id}/client-emails/fetch")
async def fetch_client_emails(lead_id: int, db: AsyncSession = Depends(get_db),
                              current_user: User = Depends(get_current_user)):
    lead = await _lead(db, lead_id, current_user)
    if not settings.GMAIL_READ_ENABLED:
        raise HTTPException(status_code=503, detail="Email history from Gmail is not switched on yet. Please tell the admin.")
    if not lead.email:
        raise HTTPException(status_code=400, detail="This client has no email address, so there is nothing to look up.")
    try:
        result = await sync_client_emails(db, current_user, lead)
    except GmailNotConnected:
        raise HTTPException(status_code=400, detail="Connect your Google account first (Appointments page), then try again.")
    except GmailPermissionMissing:
        raise HTTPException(status_code=400, detail="Your Google connection is from before email history was switched on. "
                                                    "Please disconnect and connect Google again, and allow reading email.")
    except Exception:
        raise HTTPException(status_code=502, detail="Gmail did not answer. Please try again in a few minutes.")
    return {**await _listing(db, lead, current_user), **result}
