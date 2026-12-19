"""
Client email history from Gmail: fetch emails to or from a client's address out of the mailbox the
person connected to Google (often a shared one such as fin@), when they ask. See app/models/client_email.py.

Kept: subject, Gmail's snippet (first ~200 characters), sender, recipients, time. Not kept: full text,
attachments. Emails the CRM itself sent are already on the Activity, so they are skipped here.
"""

import asyncio
import html
import logging
from datetime import datetime, timezone
from email.utils import getaddresses, parseaddr

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.client_email import ClientEmail
from app.models.interaction import LeadTimeline
from app.services.google_sync import get_google_credentials

logger = logging.getLogger(__name__)

DAYS_BACK = 365          # how far back to look
MAX_MESSAGES = 100       # per fetch, newest first


class GmailNotConnected(Exception):
    """The person has not connected Google, or the connection has expired."""


class GmailPermissionMissing(Exception):
    """Google is connected, but without permission to read Gmail (connected before it was switched on)."""


def _headers(msg: dict) -> dict:
    return {h.get("name", "").lower(): h.get("value", "") for h in (msg.get("payload") or {}).get("headers", [])}


def fetch_client_messages(creds, client_email: str, days: int = DAYS_BACK,
                          limit: int = MAX_MESSAGES) -> tuple[str, list[dict]]:
    """Blocking Google calls (run in a thread). Returns (mailbox address, raw metadata of matching messages)."""
    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    mailbox = (service.users().getProfile(userId="me").execute().get("emailAddress") or "").lower()
    addr = client_email.replace('"', "").strip()
    query = f'(from:"{addr}" OR to:"{addr}" OR cc:"{addr}") newer_than:{days}d'
    ids, page = [], None
    while len(ids) < limit:
        resp = service.users().messages().list(userId="me", q=query, maxResults=min(100, limit - len(ids)),
                                               pageToken=page).execute()
        ids += [m["id"] for m in resp.get("messages", [])]
        page = resp.get("nextPageToken")
        if not page:
            break
    out = []
    for mid in ids:
        out.append(service.users().messages().get(
            userId="me", id=mid, format="metadata", metadataHeaders=["From", "To", "Cc", "Subject"]).execute())
    return mailbox, out


def _row(lead_id: int, user_id: int, mailbox: str, client_email: str, msg: dict) -> ClientEmail:
    h = _headers(msg)
    sender = parseaddr(h.get("from", ""))[1].lower()
    recipients = ", ".join(a for _, a in getaddresses([h.get("to", ""), h.get("cc", "")]) if a)
    sent_ms = int(msg.get("internalDate") or 0)
    return ClientEmail(
        lead_id=lead_id, mailbox_user_id=user_id, mailbox_address=mailbox[:320], gmail_id=msg["id"], thread_id=msg.get("threadId"),
        direction="in" if sender == client_email.lower() else "out",
        from_addr=(h.get("from") or "")[:320] or None, to_addr=recipients or None,
        subject=(h.get("subject") or "")[:500] or None,
        snippet=html.unescape(msg.get("snippet") or "")[:1000] or None,
        sent_at=datetime.fromtimestamp(sent_ms / 1000, tz=timezone.utc) if sent_ms else datetime.now(timezone.utc),
    )


async def sync_client_emails(db: AsyncSession, user, lead) -> dict:
    """Fetch from the mailbox `user` connected; store new emails for `lead`. Returns {"found", "added", "mailbox"}."""
    creds = get_google_credentials(user)
    if not creds:
        raise GmailNotConnected()
    try:
        mailbox, messages = await asyncio.to_thread(fetch_client_messages, creds, lead.email)
    except HttpError as exc:
        status = getattr(exc.resp, "status", None)
        if status == 403:
            raise GmailPermissionMissing() from exc
        if status == 401:
            raise GmailNotConnected() from exc
        raise

    known = set((await db.execute(select(ClientEmail.gmail_id).where(
        ClientEmail.lead_id == lead.id, ClientEmail.mailbox_address == mailbox))).scalars())
    sent_by_crm = {
        (t.event_metadata or {}).get("gmail_message_id")
        for t in (await db.execute(select(LeadTimeline).where(
            LeadTimeline.lead_id == lead.id, LeadTimeline.event_type == "email_sent"))).scalars()
    }
    added = 0
    for msg in messages:
        if msg.get("id") in known or msg.get("id") in sent_by_crm:
            continue
        db.add(_row(lead.id, user.id, mailbox, lead.email, msg))
        known.add(msg["id"])
        added += 1
    await db.commit()
    logger.info("gmail history: lead %s user %s mailbox %s found %s added %s", lead.id, user.id, mailbox,
                len(messages), added)
    return {"found": len(messages), "added": added, "mailbox": mailbox}
