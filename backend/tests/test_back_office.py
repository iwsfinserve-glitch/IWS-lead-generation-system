"""
test_back_office.py — the Back Office role (IWS decision C2, December 2026).

Back Office works across every team. It may: see every lead, change contact details directly, approve
executives' update requests, assign and transfer leads, create tasks for anyone, add notes, see the user
list and reports. It may NOT delete leads or add / remove users.
"""

import pytest

from app.core.security import hash_password
from app.models.enums import LeadStatus, UserRole
from app.models.lead import Lead
from app.models.user import User
from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio


@pytest.fixture
async def bo_token(client, db_session):
    db_session.add(User(name="Back Office", username="bo@example.com", email="bo@example.com", phone_number="9999900031",
                        hashed_password=hash_password("backoffice1"), role=UserRole.back_office))
    await db_session.commit()
    res = await client.post("/api/v1/auth/login", data={"username": "bo@example.com", "password": "backoffice1"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


@pytest.fixture
async def team_lead(db_session, manager_user, sales_rep_user, lead_source):
    """A lead owned by a rep in the manager's team (Back Office is in no team)."""
    sales_rep_user.manager_id = manager_user.id
    lead = Lead(name="Team Lead", profession="Teacher", email="team@example.com", phone_number="9876503301",
                status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=sales_rep_user.id)
    db_session.add(lead)
    await db_session.commit()
    await db_session.refresh(lead)
    return lead


class TestBackOfficeMay:
    async def test_sees_every_lead(self, client, bo_token, team_lead):
        res = await client.get("/api/v1/leads/page?limit=100", headers=auth_headers(bo_token))
        assert "Team Lead" in {l["name"] for l in res.json()["items"]}
        assert (await client.get(f"/api/v1/leads/{team_lead.id}", headers=auth_headers(bo_token))).status_code == 200

    async def test_changes_contact_details_directly(self, client, bo_token, team_lead):
        res = await client.patch(f"/api/v1/leads/{team_lead.id}", headers=auth_headers(bo_token),
                                 json={"phone_number": "9876503399"})
        assert res.status_code == 200, res.text
        assert res.json()["phone_number"] == "9876503399"

    async def test_approves_any_teams_update_request(self, client, bo_token, sales_rep_token, team_lead):
        req = await client.post("/api/v1/lead-update-requests/", headers=auth_headers(sales_rep_token),
                                json={"lead_id": team_lead.id, "proposed_email": "new@example.com", "reason": "Client told us"})
        assert req.status_code == 201, req.text
        listed = await client.get("/api/v1/lead-update-requests/?status=pending", headers=auth_headers(bo_token))
        assert req.json()["id"] in {r["id"] for r in listed.json()}
        res = await client.patch(f"/api/v1/lead-update-requests/{req.json()['id']}", headers=auth_headers(bo_token),
                                 json={"status": "approved"})
        assert res.status_code == 200, res.text

    async def test_assigns_and_transfers(self, client, bo_token, team_lead, manager_user):
        res = await client.post("/api/v1/lead-transfer-requests/direct", headers=auth_headers(bo_token),
                                json={"lead_id": team_lead.id, "to_user_id": manager_user.id, "reason": "Covering"})
        assert res.status_code == 200, res.text
        targets = await client.get("/api/v1/auth/transfer-targets", headers=auth_headers(bo_token))
        assert manager_user.id in {u["id"] for u in targets.json()}

    async def test_creates_tasks_for_anyone_and_adds_notes(self, client, bo_token, sales_rep_user, team_lead):
        res = await client.post("/api/v1/tasks/", headers=auth_headers(bo_token),
                                json={"user_id": sales_rep_user.id, "title": "Call back", "lead_id": team_lead.id})
        assert res.status_code == 201, res.text
        note = await client.post(f"/api/v1/leads/{team_lead.id}/timeline", headers=auth_headers(bo_token),
                                 json={"event_type": "note", "event_metadata": {"note": "Called, no answer"}})
        assert note.status_code == 201, note.text

    async def test_sees_users_and_team_reports(self, client, bo_token):
        assert (await client.get("/api/v1/auth/users", headers=auth_headers(bo_token))).status_code == 200
        assert (await client.get("/api/v1/reports/team-performance", headers=auth_headers(bo_token))).status_code == 200


class TestBackOfficeMayNot:
    async def test_cannot_delete_leads(self, client, bo_token, team_lead):
        res = await client.delete(f"/api/v1/leads/{team_lead.id}", headers=auth_headers(bo_token))
        assert res.status_code == 403

    async def test_cannot_add_users(self, client, bo_token):
        res = await client.post("/api/v1/auth/register", headers=auth_headers(bo_token), json={
            "name": "New Person", "username": "new.person@example.com", "email": "new.person@example.com",
            "phone_number": "9999900041", "password": "newperson1", "role": "sales_rep"})
        assert res.status_code == 403
