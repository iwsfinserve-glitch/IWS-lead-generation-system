"""Client email history from Gmail (IWS, Dec 2026: Google Workspace; RMs share fin@ / fin2@ in the CRM).

Gmail is never called in tests: the fetch is replaced by fake message metadata.
- Off by default: the list is empty and fetching is refused with a plain message.
- When on: emails to/from the client are stored once (no duplicates), direction is right, and emails
  the CRM itself sent are skipped (they are already on the Activity).
- A shared mailbox: when a second person connected to the same fin@ fetches, nothing is stored twice.
- Everyone who can open the client sees the list and which mailbox each email is in.
- Plain messages when Google is not connected, lacks the read permission, or the client has no email.
"""

from unittest.mock import patch

import httplib2
import pytest
from googleapiclient.errors import HttpError

from app.api.v1.auth import GMAIL_READ_SCOPE, google_scopes
from app.core.config import settings
from app.core.security import hash_password
from app.models.enums import LeadStatus, UserRole
from app.models.interaction import LeadTimeline
from app.models.lead import Lead
from app.models.user import User
from tests.conftest import auth_headers

pytestmark = pytest.mark.asyncio
FETCH = "app.services.gmail_history.fetch_client_messages"
CREDS = "app.services.gmail_history.get_google_credentials"
CLIENT = "client.one@example.com"
BOX = "fin@iws-test.example"   # a shared company mailbox


def msg(mid, sender, to, subject, snippet, ms=1765800000000):
    return {"id": mid, "threadId": "t" + mid, "snippet": snippet, "internalDate": str(ms),
            "payload": {"headers": [{"name": "From", "value": sender}, {"name": "To", "value": to},
                                    {"name": "Subject", "value": subject}]}}


MESSAGES = [
    msg("m1", f"Client One <{CLIENT}>", "testrep@example.com", "Question about SIP", "Can we meet &amp; talk?"),
    msg("m2", "Test Rep <testrep@example.com>", CLIENT, "Re: Question about SIP", "Sure, Thursday works", ms=1765900000000),
    msg("m3", "testrep@example.com", CLIENT, "Factsheet", "Sent from the CRM"),
]


@pytest.fixture
def gmail_on(monkeypatch):
    monkeypatch.setattr(settings, "GMAIL_READ_ENABLED", True)


@pytest.fixture
async def lead(db_session, lead_source, sales_rep_user):
    row = Lead(name="Client One", email=CLIENT, phone_number="9876500201", status=LeadStatus.in_progress,
               source_id=lead_source.id, assigned_rep_id=sales_rep_user.id)
    db_session.add(row)
    sales_rep_user.google_refresh_token = "encrypted-placeholder"
    await db_session.commit()
    return row


def url(lead, tail=""):
    return f"/api/v1/leads/{lead.id}/client-emails{tail}"


async def test_off_by_default(client, sales_rep_token, lead):
    assert settings.GMAIL_READ_ENABLED is False
    listing = await client.get(url(lead), headers=auth_headers(sales_rep_token))
    assert listing.status_code == 200 and listing.json()["enabled"] is False and listing.json()["items"] == []
    res = await client.post(url(lead, "/fetch"), headers=auth_headers(sales_rep_token))
    assert res.status_code == 503 and "not switched on" in res.json()["detail"]
    assert GMAIL_READ_SCOPE not in google_scopes()


async def test_fetch_stores_once_and_skips_crm_sent(client, sales_rep_token, lead, db_session, sales_rep_user, gmail_on):
    assert GMAIL_READ_SCOPE in google_scopes()
    db_session.add(LeadTimeline(lead_id=lead.id, user_id=sales_rep_user.id, event_type="email_sent",
                                event_metadata={"subject": "Factsheet", "gmail_message_id": "m3"}))
    await db_session.commit()
    with patch(CREDS, return_value=object()), patch(FETCH, return_value=(BOX, MESSAGES)):
        res = await client.post(url(lead, "/fetch"), headers=auth_headers(sales_rep_token))
        again = await client.post(url(lead, "/fetch"), headers=auth_headers(sales_rep_token))
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["found"], body["added"]) == (3, 2)
    assert again.json()["added"] == 0 and len(again.json()["items"]) == 2          # no duplicates
    newest, older = body["items"]
    assert newest["subject"] == "Re: Question about SIP" and newest["direction"] == "out"
    assert older["direction"] == "in" and older["snippet"] == "Can we meet & talk?"
    assert newest["mailbox"] == BOX and newest["fetched_by"] == "Test Rep"
    assert newest["open_url"] == "https://mail.google.com/mail/u/?authuser=fin%40iws-test.example#all/tm2"


async def test_shared_mailbox_stored_once(client, sales_rep_token, admin_token, lead, gmail_on):
    with patch(CREDS, return_value=object()), patch(FETCH, return_value=(BOX, MESSAGES[:1])):
        await client.post(url(lead, "/fetch"), headers=auth_headers(sales_rep_token))
        # someone else connected to the same fin@ mailbox fetches the same client
        res = await client.post(url(lead, "/fetch"), headers=auth_headers(admin_token))
    assert res.status_code == 200 and res.json()["added"] == 0 and len(res.json()["items"]) == 1
    item = res.json()["items"][0]
    assert item["mailbox"] == BOX and item["fetched_by"] == "Test Rep" and item["open_url"]

    # a different mailbox (e.g. fin2@) holding a copy of the same email is its own entry
    with patch(CREDS, return_value=object()), patch(FETCH, return_value=("fin2@iws-test.example", MESSAGES[:1])):
        res = await client.post(url(lead, "/fetch"), headers=auth_headers(admin_token))
    assert res.json()["added"] == 1 and len(res.json()["items"]) == 2


async def test_rm_outside_team_cannot_see_or_fetch(client, lead, db_session, gmail_on):
    db_session.add(User(name="Other Rep", username="other2@example.com", email="other2@example.com",
                        phone_number="9999900082", hashed_password=hash_password("other123"), role=UserRole.sales_rep))
    await db_session.commit()
    token = (await client.post("/api/v1/auth/login", data={"username": "other2@example.com", "password": "other123"})).json()["access_token"]
    with patch(FETCH, return_value=(BOX, MESSAGES)) as fetch:
        assert (await client.get(url(lead), headers=auth_headers(token))).status_code in (403, 404)
        assert (await client.post(url(lead, "/fetch"), headers=auth_headers(token))).status_code in (403, 404)
    fetch.assert_not_called()


async def test_plain_messages(client, sales_rep_token, lead, db_session, gmail_on):
    with patch(CREDS, return_value=None):
        res = await client.post(url(lead, "/fetch"), headers=auth_headers(sales_rep_token))
    assert res.status_code == 400 and "Connect your Google account" in res.json()["detail"]

    denied = HttpError(httplib2.Response({"status": "403"}), b'{"error": {"message": "insufficientPermissions"}}')
    with patch(CREDS, return_value=object()), patch(FETCH, side_effect=denied):
        res = await client.post(url(lead, "/fetch"), headers=auth_headers(sales_rep_token))
    assert res.status_code == 400 and "connect Google again" in res.json()["detail"]

    lead.email = None
    await db_session.commit()
    res = await client.post(url(lead, "/fetch"), headers=auth_headers(sales_rep_token))
    assert res.status_code == 400 and "no email address" in res.json()["detail"]
