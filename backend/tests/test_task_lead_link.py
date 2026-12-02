"""
test_task_lead_link.py — tasks are linked to the client/lead they are about (tasks.lead_id).

Covers:
- creating a task with a lead returns lead_id and lead_name
- tasks without a lead still work
- an unknown lead is refused (404)
- a sales rep cannot link a lead that is not assigned to them (403), but can link their own
- GET /tasks/?lead_id= lists only that lead's tasks
"""

import pytest
from datetime import datetime, timedelta, timezone

from app.models.lead import Lead
from app.models.enums import LeadStatus
from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio


def future_date(offset_days: int) -> str:
    return (datetime.now(timezone.utc).date() + timedelta(days=offset_days)).isoformat()


@pytest.fixture
async def rep_lead(db_session, lead_source, sales_rep_user):
    lead = Lead(
        name="Rep Lead", profession="Doctor", email="replead@example.com", phone_number="9876500001",
        status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=sales_rep_user.id,
    )
    db_session.add(lead)
    await db_session.commit()
    await db_session.refresh(lead)
    return lead


class TestTaskLeadLink:
    async def test_task_created_with_lead_returns_lead_name(self, client, admin_token, admin_user, sample_lead):
        res = await client.post("/api/v1/tasks/", headers=auth_headers(admin_token), json={
            "user_id": admin_user.id, "title": "Collect signature", "due": future_date(2), "lead_id": sample_lead.id,
        })
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["lead_id"] == sample_lead.id
        assert body["lead_name"] == "Sample Lead"
        assert body["title"] == "Collect signature"          # the name is no longer glued onto the title

    async def test_task_without_lead_still_works(self, client, admin_token, admin_user):
        res = await client.post("/api/v1/tasks/", headers=auth_headers(admin_token), json={
            "user_id": admin_user.id, "title": "Internal reminder",
        })
        assert res.status_code == 201, res.text
        assert res.json()["lead_id"] is None
        assert res.json()["lead_name"] is None

    async def test_unknown_lead_is_refused(self, client, admin_token, admin_user):
        res = await client.post("/api/v1/tasks/", headers=auth_headers(admin_token), json={
            "user_id": admin_user.id, "title": "Ghost task", "lead_id": 999999,
        })
        assert res.status_code == 404

    async def test_sales_rep_cannot_link_someone_elses_lead(self, client, sales_rep_token, sample_lead):
        # sample_lead is assigned to the admin, not to the rep
        res = await client.post("/api/v1/tasks/self", headers=auth_headers(sales_rep_token), json={
            "title": "Peek at another rep's client", "lead_id": sample_lead.id,
        })
        assert res.status_code == 403

    async def test_sales_rep_can_link_own_lead(self, client, sales_rep_token, rep_lead):
        res = await client.post("/api/v1/tasks/self", headers=auth_headers(sales_rep_token), json={
            "title": "Send SIP form", "lead_id": rep_lead.id,
        })
        assert res.status_code == 201, res.text
        assert res.json()["lead_name"] == "Rep Lead"

    async def test_list_filters_by_lead(self, client, sales_rep_token, rep_lead):
        h = auth_headers(sales_rep_token)
        await client.post("/api/v1/tasks/self", headers=h, json={"title": "For the client", "lead_id": rep_lead.id})
        await client.post("/api/v1/tasks/self", headers=h, json={"title": "Not for the client"})
        res = await client.get(f"/api/v1/tasks/?lead_id={rep_lead.id}", headers=h)
        assert res.status_code == 200
        titles = [t["title"] for t in res.json()]
        assert titles == ["For the client"]
