"""
test_lead_visibility.py — who sees which leads (IWS decisions B1 and B2, December 2026).

Set-up: a manager with one rep in their team, a second rep in no team, and four leads:
  mine  (rep in the team)      other (the outside rep)
  mgr   (the manager's own)    pool  (unassigned)

- A rep sees their own leads and the unassigned pool, nothing else: lists, page, counts, single lead.
- A manager sees their own, their team's and the unassigned leads, not another team's.
- An admin sees everything.
- Leads someone cannot see are refused (403) on the detail, timeline, edit, email history and task link.
- Claiming an unassigned lead makes it the rep's; it then disappears from the other rep's view.
"""

import pytest

from app.core.security import hash_password
from app.models.enums import LeadStatus, UserRole
from app.models.lead import Lead
from app.models.user import User
from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio


@pytest.fixture
async def world(db_session, manager_user, sales_rep_user, lead_source):
    sales_rep_user.manager_id = manager_user.id
    outsider = User(name="Outside Rep", username="outside@example.com", email="outside@example.com",
                    phone_number="9999900009", hashed_password=hash_password("outside123"), role=UserRole.sales_rep)
    db_session.add(outsider)
    await db_session.commit()

    def lead(name, owner, n):
        return Lead(name=name, profession="Teacher", email=f"{name.lower()}@example.com", phone_number=f"98765011{n:02d}",
                    status=LeadStatus.in_progress if owner else LeadStatus.unassigned,
                    source_id=lead_source.id, assigned_rep_id=owner)
    leads = {
        "mine": lead("Mine", sales_rep_user.id, 1),
        "other": lead("Other", outsider.id, 2),
        "mgr": lead("Mgr", manager_user.id, 3),
        "pool": lead("Pool", None, 4),
    }
    db_session.add_all(leads.values())
    await db_session.commit()
    return {"ids": {k: v.id for k, v in leads.items()}, "outsider": outsider}


@pytest.fixture
async def outsider_token(client, world):
    res = await client.post("/api/v1/auth/login", data={"username": "outside@example.com", "password": "outside123"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


async def names(client, token, url="/api/v1/leads/page?limit=100"):
    res = await client.get(url, headers=auth_headers(token))
    assert res.status_code == 200, res.text
    body = res.json()
    items = body["items"] if isinstance(body, dict) else body
    return {l["name"] for l in items}


class TestLists:
    async def test_rep_sees_own_and_unassigned(self, client, sales_rep_token, world):
        assert await names(client, sales_rep_token) == {"Mine", "Pool"}
        assert await names(client, sales_rep_token, "/api/v1/leads/?limit=100") == {"Mine", "Pool"}

    async def test_rep_cannot_widen_with_a_filter(self, client, sales_rep_token, world):
        other_owner = world["outsider"].id
        assert await names(client, sales_rep_token, f"/api/v1/leads/page?assigned_rep_id={other_owner}") == set()

    async def test_manager_sees_own_team_and_unassigned(self, client, manager_token, world):
        assert await names(client, manager_token) == {"Mine", "Mgr", "Pool"}

    async def test_admin_sees_everything(self, client, admin_token, world):
        assert {"Mine", "Other", "Mgr", "Pool"} <= await names(client, admin_token)

    async def test_counts_follow_the_same_rules(self, client, sales_rep_token, world):
        res = await client.get("/api/v1/leads/summary", headers=auth_headers(sales_rep_token))
        assert res.json()["total"] == 2


class TestSingleLead:
    @pytest.mark.parametrize("path", ["", "/timeline"])
    async def test_rep_refused_on_another_reps_lead(self, client, sales_rep_token, world, path):
        res = await client.get(f"/api/v1/leads/{world['ids']['other']}{path}", headers=auth_headers(sales_rep_token))
        assert res.status_code == 403

    async def test_rep_can_open_unassigned_and_own(self, client, sales_rep_token, world):
        for key in ("mine", "pool"):
            res = await client.get(f"/api/v1/leads/{world['ids'][key]}", headers=auth_headers(sales_rep_token))
            assert res.status_code == 200, key

    async def test_manager_refused_on_another_teams_lead(self, client, manager_token, world):
        lid = world["ids"]["other"]
        h = auth_headers(manager_token)
        assert (await client.get(f"/api/v1/leads/{lid}", headers=h)).status_code == 403
        assert (await client.patch(f"/api/v1/leads/{lid}", headers=h, json={"status": "potential"})).status_code == 403
        assert (await client.get(f"/api/v1/emails/history/{lid}", headers=h)).status_code == 403

    async def test_manager_opens_team_lead(self, client, manager_token, world):
        res = await client.get(f"/api/v1/leads/{world['ids']['mine']}", headers=auth_headers(manager_token))
        assert res.status_code == 200

    async def test_task_cannot_link_a_hidden_lead(self, client, manager_token, world):
        res = await client.post("/api/v1/tasks/self", headers=auth_headers(manager_token),
                                json={"title": "Peek", "lead_id": world["ids"]["other"]})
        assert res.status_code == 403


class TestClaim:
    async def test_claimed_lead_leaves_the_pool_for_others(self, client, sales_rep_token, outsider_token, world):
        pool = world["ids"]["pool"]
        assert "Pool" in await names(client, outsider_token)
        res = await client.patch(f"/api/v1/leads/{pool}/claim", headers=auth_headers(sales_rep_token))
        assert res.status_code == 200, res.text
        assert "Pool" not in await names(client, outsider_token)
        assert (await client.get(f"/api/v1/leads/{pool}", headers=auth_headers(outsider_token))).status_code == 403
        assert "Pool" in await names(client, sales_rep_token)
