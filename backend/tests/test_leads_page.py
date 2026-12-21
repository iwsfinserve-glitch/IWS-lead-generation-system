"""
test_leads_page.py — GET /api/v1/leads/page returns one page of leads plus the total that match.

The Lead Database page used to load every lead (limit=20000) and filter in the browser; it now asks the
server for one page at a time.
"""

import pytest

from app.models.lead import Lead
from app.models.enums import LeadStatus
from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio

STATUSES = [LeadStatus.unassigned, LeadStatus.in_progress, LeadStatus.potential, LeadStatus.non_potential]


@pytest.fixture
async def many_leads(db_session, lead_source, sales_rep_user):
    # 23 leads with mixed-case names; every 4th unassigned; status cycles through STATUSES
    for i in range(23):
        st = STATUSES[i % 4]
        db_session.add(Lead(
            name=(f"lead {i:02d}" if i % 2 else f"Lead {i:02d}"), profession="Tester", email=f"p{i}@example.com",
            phone_number=f"98700{i:05d}", status=st, source_id=lead_source.id,
            assigned_rep_id=None if st == LeadStatus.unassigned else sales_rep_user.id,
        ))
    await db_session.commit()


async def page(client, token, **params):
    res = await client.get("/api/v1/leads/page", headers=auth_headers(token), params=params)
    assert res.status_code == 200, res.text
    return res.json()


class TestLeadsPage:
    async def test_total_and_page_size(self, client, admin_token, many_leads):
        body = await page(client, admin_token, limit=10)
        assert body["total"] == 23 and len(body["items"]) == 10 and body["skip"] == 0 and body["limit"] == 10

    async def test_pages_follow_on_without_overlap(self, client, admin_token, many_leads):
        seen = []
        for skip in (0, 10, 20):
            seen += [l["id"] for l in (await page(client, admin_token, limit=10, skip=skip))["items"]]
        assert len(seen) == 23 and len(set(seen)) == 23

    async def test_sorted_by_name_ignoring_case(self, client, admin_token, many_leads):
        names = [l["name"] for l in (await page(client, admin_token, limit=100))["items"]]
        assert names == sorted(names, key=str.lower)

    async def test_several_statuses_for_the_active_tab(self, client, admin_token, many_leads):
        body = await page(client, admin_token, statuses="in_progress,potential", limit=100)
        assert body["total"] == 12
        assert {l["status"] for l in body["items"]} == {"in_progress", "potential"}

    async def test_unknown_status_is_refused(self, client, admin_token, many_leads):
        res = await client.get("/api/v1/leads/page", headers=auth_headers(admin_token), params={"statuses": "in_progress,nope"})
        assert res.status_code == 422

    async def test_unassigned_only(self, client, admin_token, many_leads):
        body = await page(client, admin_token, unassigned_only="true", limit=100)
        assert body["total"] == 6 and all(l["assigned_rep_id"] is None for l in body["items"])

    async def test_search_and_total_agree(self, client, admin_token, many_leads):
        body = await page(client, admin_token, search="LEAD", limit=5)            # case-insensitive, paged
        assert body["total"] == 23 and len(body["items"]) == 5
        body = await page(client, admin_token, search="lead 15", limit=5)         # every word must match
        assert body["total"] == 1 and body["items"][0]["name"] == "lead 15"

    async def test_page_size_is_capped(self, client, admin_token, many_leads):
        res = await client.get("/api/v1/leads/page", headers=auth_headers(admin_token), params={"limit": 500})
        assert res.status_code == 422

    async def test_old_list_endpoint_unchanged(self, client, admin_token, many_leads):
        res = await client.get("/api/v1/leads/", headers=auth_headers(admin_token), params={"limit": 100})
        assert res.status_code == 200 and len(res.json()) == 23
