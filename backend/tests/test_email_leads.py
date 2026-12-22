"""
test_email_leads.py — who may email a lead from the Email Leads page.

Admin and Back Office may email any lead (they usually have none of their own); an executive may not email
a colleague's lead. Google is mocked: no email is ever sent.
"""

from unittest.mock import MagicMock, patch

import pytest

from app.core.security import hash_password
from app.models.enums import LeadStatus, UserRole
from app.models.lead import Lead
from app.models.user import User
from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio


async def _user(client, db_session, role, username, phone):
    user = User(name=username.split("@")[0], username=username, email=username, phone_number=phone,
                hashed_password=hash_password("testpass1"), role=role)
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    res = await client.post("/api/v1/auth/login", data={"username": username, "password": "testpass1"})
    assert res.status_code == 200, res.text
    return user, auth_headers(res.json()["access_token"])


@pytest.fixture
async def reps_lead(db_session, sales_rep_user, lead_source):
    lead = Lead(name="Reps Lead", profession="Teacher", email="lead@example.com", phone_number="9876503401",
                status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=sales_rep_user.id)
    db_session.add(lead)
    await db_session.commit()
    await db_session.refresh(lead)
    return lead


@pytest.fixture
def gmail():
    service = MagicMock()
    service.users().messages().send().execute.return_value = {"id": "msg-1"}
    service.reset_mock()
    with patch("app.api.v1.emails.get_google_credentials", return_value=object()), \
         patch("app.api.v1.emails.build", return_value=service) as build:
        yield build


@pytest.mark.parametrize("role", [UserRole.admin, UserRole.back_office])
async def test_office_wide_roles_find_and_email_any_lead(client, db_session, reps_lead, gmail, role):
    _, headers = await _user(client, db_session, role, "office@example.com", "9999900041")
    # What the page's lead picker asks for these roles: no assigned_rep_id filter.
    found = await client.get("/api/v1/leads/?limit=20&search=Reps", headers=headers)
    assert [l["id"] for l in found.json()] == [reps_lead.id]

    res = await client.post("/api/v1/emails/send", headers=headers,
                            json={"lead_id": reps_lead.id, "subject": "Hello", "body": "Test"})
    assert res.status_code == 200, res.text
    assert gmail.called
    history = await client.get(f"/api/v1/emails/history/{reps_lead.id}", headers=headers)
    assert history.status_code == 200 and len(history.json()) == 1


async def test_executive_cannot_email_a_colleagues_lead(client, db_session, reps_lead, gmail):
    _, headers = await _user(client, db_session, UserRole.sales_rep, "other@example.com", "9999900042")
    res = await client.post("/api/v1/emails/send", headers=headers,
                            json={"lead_id": reps_lead.id, "subject": "Hello", "body": "Test"})
    assert res.status_code == 403
    assert not gmail.called
