"""AI catch-up summary on the client page (IWS mock-up; Gemini OK'd by IWS on 14 Dec 2026).

- Nothing recorded: a plain "nothing yet" answer, and Gemini is NOT called.
- With history: the summary is made from notes, tasks, meetings and history; phone and email are not sent;
  the latest summary can be read back.
- Someone who cannot open the client cannot get a summary either.
- Gemini failing gives a plain 503 message.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.client import get_ai_client
from app.ai.exceptions import AIServiceError
from app.ai.features.catch_up import CatchUpResult
from app.api.v1.ai_catch_up import describe
from app.core.security import hash_password
from app.main import app
from app.models.client_notes import ClientNotes
from app.models.enums import LeadStatus, UserRole
from app.models.interaction import Appointment, LeadTimeline, Task
from app.models.lead import Lead
from app.models.user import User
from tests.conftest import auth_headers

pytestmark = pytest.mark.asyncio
RUN = "app.api.v1.ai_catch_up.CatchUpFeature.run"
RESULT = CatchUpResult(summary="Teacher, interested in debt funds.", last_contact="Call on 10 Dec 2026",
                       open_items=["Send factsheet"], next_step="Send the factsheet and book a review.")


@pytest.fixture(autouse=True)
def stub_client():
    app.dependency_overrides[get_ai_client] = lambda: object()
    yield
    app.dependency_overrides.pop(get_ai_client, None)


@pytest.fixture
async def lead(db_session, lead_source, sales_rep_user):
    row = Lead(name="Catch Client", profession="Teacher", email="catch@example.com", phone_number="9876500123",
               status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=sales_rep_user.id)
    db_session.add(row)
    await db_session.commit()
    return row


async def fill(db_session, lead, rep):
    soon = datetime.now(timezone.utc) + timedelta(days=3)
    db_session.add_all([
        LeadTimeline(lead_id=lead.id, user_id=rep.id, event_type="note", event_metadata={"note": "Interested in debt funds"}),
        Task(user_id=rep.id, assigned_by=rep.id, lead_id=lead.id, title="Send factsheet"),
        Appointment(lead_id=lead.id, user_id=rep.id, title="Portfolio review", start_time=soon, end_time=soon + timedelta(hours=1)),
        ClientNotes(lead_id=lead.id, risk_appetite="Low"),
    ])
    await db_session.commit()


async def test_nothing_recorded_no_ai_call(client, sales_rep_token, lead):
    with patch(RUN, new_callable=AsyncMock) as run:
        res = await client.post(f"/api/v1/leads/{lead.id}/ai/catch-up", headers=auth_headers(sales_rep_token))
    assert res.status_code == 200, res.text
    assert res.json()["has_sufficient_data"] is False
    run.assert_not_called()


async def test_summary_from_history_without_contact_details(client, sales_rep_token, lead, db_session, sales_rep_user):
    await fill(db_session, lead, sales_rep_user)
    with patch(RUN, new_callable=AsyncMock, return_value=RESULT) as run:
        res = await client.post(f"/api/v1/leads/{lead.id}/ai/catch-up", headers=auth_headers(sales_rep_token))
    assert res.status_code == 200, res.text
    assert res.json()["summary"] == RESULT.summary and res.json()["has_sufficient_data"] is True
    context = run.call_args.args[0]
    text = str(context)
    assert "Interested in debt funds" in text and "Send factsheet" in text and "Portfolio review" in text
    assert "Risk appetite: Low" in text
    assert "9876500123" not in text and "catch@example.com" not in text      # no contact details sent

    again = await client.get(f"/api/v1/leads/{lead.id}/ai/catch-up", headers=auth_headers(sales_rep_token))
    assert again.status_code == 200 and again.json()["next_step"] == RESULT.next_step


async def test_get_before_any_summary_is_404(client, sales_rep_token, lead):
    res = await client.get(f"/api/v1/leads/{lead.id}/ai/catch-up", headers=auth_headers(sales_rep_token))
    assert res.status_code == 404


async def test_other_rm_cannot_get_a_summary(client, lead, db_session, sales_rep_user):
    other = User(name="Other Rep", username="other@example.com", email="other@example.com", phone_number="9999900081",
                 hashed_password=hash_password("other123"), role=UserRole.sales_rep)
    db_session.add(other)
    await db_session.commit()
    token = (await client.post("/api/v1/auth/login", data={"username": "other@example.com", "password": "other123"})).json()["access_token"]
    await fill(db_session, lead, sales_rep_user)
    with patch(RUN, new_callable=AsyncMock, return_value=RESULT) as run:
        res = await client.post(f"/api/v1/leads/{lead.id}/ai/catch-up", headers=auth_headers(token))
    assert res.status_code in (403, 404)
    run.assert_not_called()


async def test_ai_failure_is_plain_503(client, sales_rep_token, lead, db_session, sales_rep_user):
    await fill(db_session, lead, sales_rep_user)
    with patch(RUN, new_callable=AsyncMock, side_effect=AIServiceError("Gemini SDK call failed: 500")):
        res = await client.post(f"/api/v1/leads/{lead.id}/ai/catch-up", headers=auth_headers(sales_rep_token))
    assert res.status_code == 503 and "try again" in res.json()["detail"]


async def test_describe_skips_automatic_emails():
    assert describe("email_sent", {"appointment_id": 3, "subject": "Appointment confirmed"}) is None
    assert describe("email_sent", {"subject": "Your portfolio"}) == "Email sent: Your portfolio"
    assert describe("task_completed", {"title": "Call", "outcome": "Will invest", "outcome_type": "call"}) == \
        'Task done "Call" (Call: Will invest)'
