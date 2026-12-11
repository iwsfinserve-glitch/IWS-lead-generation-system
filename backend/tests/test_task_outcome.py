"""
test_task_outcome.py — "Done → what happened?" (client profile mock-up).

- Marking a client's task done with an outcome puts one entry on the client's Activity with the outcome and its type.
- Done without an outcome still records "task done".
- Cancelling a client's task records the reason.
- A task with no client records nothing; an outcome of an unknown type is refused.
- Re-saving an already-done task does not add a second entry.
"""

import pytest
from sqlalchemy import select

from app.models.enums import LeadStatus
from app.models.interaction import LeadTimeline
from app.models.lead import Lead
from tests.conftest import auth_headers

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def rep_lead(db_session, lead_source, sales_rep_user):
    lead = Lead(name="Outcome Client", profession="Teacher", email="outcome@example.com", phone_number="9876500091",
                status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=sales_rep_user.id)
    db_session.add(lead)
    await db_session.commit()
    return lead.id


async def new_task(client, token, **extra):
    res = await client.post("/api/v1/tasks/self", headers=auth_headers(token), json={"title": "Send factsheet", **extra})
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def events(db_session, lead_id):
    rows = (await db_session.execute(select(LeadTimeline.event_type, LeadTimeline.event_metadata).where(
        LeadTimeline.lead_id == lead_id, LeadTimeline.event_type.in_(["task_completed", "task_cancelled"])))).all()
    return [(e, m) for e, m in rows]


async def test_done_with_outcome_goes_on_activity(client, sales_rep_token, rep_lead, db_session):
    task = await new_task(client, sales_rep_token, lead_id=rep_lead)
    res = await client.patch(f"/api/v1/tasks/{task}", headers=auth_headers(sales_rep_token), json={
        "status": "completed", "outcome": "Sent it on WhatsApp; she will read it before Thursday", "outcome_type": "whatsapp"})
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "completed"
    [(event, meta)] = await events(db_session, rep_lead)
    assert event == "task_completed"
    assert meta["title"] == "Send factsheet" and meta["outcome_type"] == "whatsapp"
    assert meta["outcome"].startswith("Sent it on WhatsApp") and meta["by"] == "Test Rep"

    # saving "completed" again adds nothing
    await client.patch(f"/api/v1/tasks/{task}", headers=auth_headers(sales_rep_token), json={"status": "completed"})
    assert len(await events(db_session, rep_lead)) == 1


async def test_done_without_outcome(client, sales_rep_token, rep_lead, db_session):
    task = await new_task(client, sales_rep_token, lead_id=rep_lead)
    await client.patch(f"/api/v1/tasks/{task}", headers=auth_headers(sales_rep_token), json={"status": "completed", "outcome": "  "})
    [(event, meta)] = await events(db_session, rep_lead)
    assert event == "task_completed" and "outcome" not in meta


async def test_cancel_records_reason(client, sales_rep_token, rep_lead, db_session):
    task = await new_task(client, sales_rep_token, lead_id=rep_lead)
    await client.patch(f"/api/v1/tasks/{task}", headers=auth_headers(sales_rep_token),
                       json={"status": "cancelled", "cancel_reason": "Client chose a lump sum instead"})
    [(event, meta)] = await events(db_session, rep_lead)
    assert event == "task_cancelled" and meta["reason"] == "Client chose a lump sum instead"


async def test_task_without_client_records_nothing(client, sales_rep_token, db_session):
    task = await new_task(client, sales_rep_token)
    res = await client.patch(f"/api/v1/tasks/{task}", headers=auth_headers(sales_rep_token),
                             json={"status": "completed", "outcome": "Done", "outcome_type": "note"})
    assert res.status_code == 200
    rows = (await db_session.execute(select(LeadTimeline.id).where(LeadTimeline.event_type == "task_completed"))).all()
    assert rows == []


async def test_unknown_outcome_type_refused(client, sales_rep_token, rep_lead):
    task = await new_task(client, sales_rep_token, lead_id=rep_lead)
    res = await client.patch(f"/api/v1/tasks/{task}", headers=auth_headers(sales_rep_token),
                             json={"status": "completed", "outcome": "x", "outcome_type": "carrier pigeon"})
    assert res.status_code == 422
