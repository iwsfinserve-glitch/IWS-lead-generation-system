"""
test_task_edit_cancel.py — editing tasks, cancelling with a reason, and who may do what.

Covers:
- a rep edits the title, notes, priority and client of their own task
- a rep cannot link someone else's lead when editing
- cancelling needs a reason; the reason and time are kept; the task leaves the pending list order
- a rep cannot cancel a task their manager assigned; a manager can
- re-opening a cancelled task clears the cancellation; a rep cannot reopen a manager-assigned one
- a rep still cannot move the due date of a manager-assigned task
"""

import pytest
from datetime import datetime, timedelta, timezone

from app.models.lead import Lead
from app.models.enums import LeadStatus
from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio


def day(offset: int) -> str:
    return (datetime.now(timezone.utc).date() + timedelta(days=offset)).isoformat()


@pytest.fixture
async def team(db_session, manager_user, sales_rep_user):
    sales_rep_user.manager_id = manager_user.id
    await db_session.commit()


@pytest.fixture
async def rep_lead(db_session, lead_source, sales_rep_user):
    lead = Lead(name="Edit Lead", profession="Lawyer", email="edit@example.com", phone_number="9876500077",
                status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=sales_rep_user.id)
    db_session.add(lead)
    await db_session.commit()
    return lead


async def own_task(client, token, **extra):
    res = await client.post("/api/v1/tasks/self", headers=auth_headers(token), json={"title": "Original", **extra})
    assert res.status_code == 201, res.text
    return res.json()


class TestEditTask:
    async def test_rep_edits_own_task(self, client, sales_rep_token, rep_lead):
        task = await own_task(client, sales_rep_token)
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=auth_headers(sales_rep_token), json={
            "title": "Lump sum instead of SIP", "notes": "Client changed plan", "priority": "high", "lead_id": rep_lead.id,
        })
        assert res.status_code == 200, res.text
        body = res.json()
        assert (body["title"], body["notes"], body["priority"], body["lead_name"]) == (
            "Lump sum instead of SIP", "Client changed plan", "high", "Edit Lead")

    async def test_rep_cannot_link_someone_elses_lead_when_editing(self, client, sales_rep_token, sample_lead):
        task = await own_task(client, sales_rep_token)
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=auth_headers(sales_rep_token),
                                 json={"lead_id": sample_lead.id})
        assert res.status_code == 403

    async def test_rep_cannot_move_due_date_of_manager_task(self, client, manager_token, sales_rep_token, sales_rep_user, team):
        task = (await client.post("/api/v1/tasks/", headers=auth_headers(manager_token), json={
            "user_id": sales_rep_user.id, "title": "From manager", "due": day(3)})).json()
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=auth_headers(sales_rep_token), json={"due": day(10)})
        assert res.status_code == 403


class TestCancelTask:
    async def test_cancel_needs_a_reason(self, client, sales_rep_token):
        task = await own_task(client, sales_rep_token)
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=auth_headers(sales_rep_token), json={"status": "cancelled"})
        assert res.status_code == 422
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=auth_headers(sales_rep_token),
                                 json={"status": "cancelled", "cancel_reason": "  "})
        assert res.status_code == 422

    async def test_cancel_keeps_reason_and_time(self, client, sales_rep_token):
        h = auth_headers(sales_rep_token)
        task = await own_task(client, sales_rep_token, due=day(1))
        other = await own_task(client, sales_rep_token, due=day(5))
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=h,
                                 json={"status": "cancelled", "cancel_reason": "Client chose a lump sum"})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["status"] == "cancelled" and body["cancel_reason"] == "Client chose a lump sum"
        assert body["cancelled_at"] is not None and body["completed_at"] is None
        ids = [t["id"] for t in (await client.get("/api/v1/tasks/", headers=h)).json()]
        assert ids.index(other["id"]) < ids.index(task["id"]), "cancelled task should sort after pending ones"

    async def test_rep_cannot_cancel_manager_assigned_task(self, client, manager_token, sales_rep_token, sales_rep_user, team):
        task = (await client.post("/api/v1/tasks/", headers=auth_headers(manager_token), json={
            "user_id": sales_rep_user.id, "title": "From manager"})).json()
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=auth_headers(sales_rep_token),
                                 json={"status": "cancelled", "cancel_reason": "Not needed"})
        assert res.status_code == 403
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=auth_headers(manager_token),
                                 json={"status": "cancelled", "cancel_reason": "Not needed"})
        assert res.status_code == 200, res.text

    async def test_reopen_clears_cancellation(self, client, sales_rep_token):
        h = auth_headers(sales_rep_token)
        task = await own_task(client, sales_rep_token)
        await client.patch(f"/api/v1/tasks/{task['id']}", headers=h, json={"status": "cancelled", "cancel_reason": "Oops"})
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=h, json={"status": "needsAction"})
        assert res.status_code == 200
        assert res.json()["cancel_reason"] is None and res.json()["cancelled_at"] is None

    async def test_rep_cannot_reopen_manager_cancelled_task(self, client, manager_token, sales_rep_token, sales_rep_user, team):
        task = (await client.post("/api/v1/tasks/", headers=auth_headers(manager_token), json={
            "user_id": sales_rep_user.id, "title": "From manager"})).json()
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=auth_headers(manager_token),
                                 json={"status": "cancelled", "cancel_reason": "Client moved away"})
        assert res.status_code == 200, res.text
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=auth_headers(sales_rep_token),
                                 json={"status": "needsAction"})
        assert res.status_code == 403
        res = await client.patch(f"/api/v1/tasks/{task['id']}", headers=auth_headers(manager_token),
                                 json={"status": "needsAction"})
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "needsAction" and res.json()["cancel_reason"] is None
