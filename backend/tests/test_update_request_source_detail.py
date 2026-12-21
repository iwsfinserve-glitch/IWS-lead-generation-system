"""
test_update_request_source_detail.py — sales reps change a lead's source (and its detail) through an
update request that their manager approves.

Covers: Referral / Other need a detail in the request, the detail is applied on approval, a new source
without a detail clears the old one, a detail-only correction, "no real change" being refused, and the
request showing source names from its own snapshot.
"""

import pytest

from app.models.lead import Lead, LeadSource
from app.models.enums import LeadStatus
from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio

URL = "/api/v1/lead-update-requests/"


@pytest.fixture
async def setup(db_session, sales_rep_user, manager_user):
    sources = {n: LeadSource(name=n, priority="medium") for n in ("Website", "Referral", "Other")}
    db_session.add_all(sources.values())
    sales_rep_user.manager_id = manager_user.id
    await db_session.commit()
    lead = Lead(name="Rep Lead", profession="Teacher", email="replead@example.com", phone_number="9876500011",
                status=LeadStatus.in_progress,
                source_id=sources["Website"].id, assigned_rep_id=sales_rep_user.id)
    db_session.add(lead)
    await db_session.commit()
    await db_session.refresh(lead)
    return {"lead": lead, "src": {n: s.id for n, s in sources.items()}}


async def request(client, token, lead_id, **proposed):
    return await client.post(URL, headers=auth_headers(token),
                             json={"lead_id": lead_id, "reason": "Client told us", **proposed})


async def approve(client, token, req_id):
    return await client.patch(f"{URL}{req_id}", headers=auth_headers(token), json={"status": "approved"})


async def get_lead(client, token, lead_id):
    return (await client.get(f"/api/v1/leads/{lead_id}", headers=auth_headers(token))).json()


class TestUpdateRequestSourceDetail:
    async def test_referral_without_detail_is_refused(self, client, sales_rep_token, setup):
        res = await request(client, sales_rep_token, setup["lead"].id, proposed_source_id=setup["src"]["Referral"])
        assert res.status_code == 422
        assert "who referred them" in res.json()["detail"]

    async def test_blank_detail_counts_as_missing(self, client, sales_rep_token, setup):
        res = await request(client, sales_rep_token, setup["lead"].id,
                            proposed_source_id=setup["src"]["Other"], proposed_source_detail="   ")
        assert res.status_code == 422

    async def test_referral_with_detail_is_applied_on_approval(self, client, sales_rep_token, manager_token, setup):
        lead_id = setup["lead"].id
        res = await request(client, sales_rep_token, lead_id,
                            proposed_source_id=setup["src"]["Referral"], proposed_source_detail="  An existing client  ")
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["proposed_source_detail"] == "An existing client"
        assert body["proposed_source_name"] == "Referral"
        assert body["current_source_name"] == "Website"

        res = await approve(client, manager_token, body["id"])
        assert res.status_code == 200, res.text
        lead = await get_lead(client, manager_token, lead_id)
        assert lead["source_id"] == setup["src"]["Referral"]
        assert lead["source_detail"] == "An existing client"

    async def test_new_source_without_detail_clears_old_detail(self, client, db_session, sales_rep_token, manager_token, setup):
        lead = setup["lead"]
        lead.source_id, lead.source_detail = setup["src"]["Referral"], "Old referrer"
        await db_session.commit()

        res = await request(client, sales_rep_token, lead.id, proposed_source_id=setup["src"]["Website"])
        assert res.status_code == 201, res.text
        assert res.json()["current_source_detail"] == "Old referrer"
        assert (await approve(client, manager_token, res.json()["id"])).status_code == 200
        after = await get_lead(client, manager_token, lead.id)
        assert after["source_id"] == setup["src"]["Website"]
        assert after["source_detail"] is None

    async def test_detail_only_correction(self, client, db_session, sales_rep_token, manager_token, setup):
        lead = setup["lead"]
        lead.source_id, lead.source_detail = setup["src"]["Referral"], "Wrong name"
        await db_session.commit()

        res = await request(client, sales_rep_token, lead.id, proposed_source_detail="Right name")
        assert res.status_code == 201, res.text
        assert res.json()["proposed_source_id"] is None
        assert (await approve(client, manager_token, res.json()["id"])).status_code == 200
        after = await get_lead(client, manager_token, lead.id)
        assert after["source_id"] == setup["src"]["Referral"]
        assert after["source_detail"] == "Right name"

    async def test_same_source_and_detail_is_no_change(self, client, sales_rep_token, setup):
        res = await request(client, sales_rep_token, setup["lead"].id, proposed_source_id=setup["src"]["Website"])
        assert res.status_code == 422
        assert "At least one field" in res.json()["detail"]

    async def test_other_fields_still_work_without_source(self, client, sales_rep_token, manager_token, setup):
        res = await request(client, sales_rep_token, setup["lead"].id, proposed_email="new@example.com")
        assert res.status_code == 201, res.text
        assert res.json()["proposed_source_detail"] is None
        assert (await approve(client, manager_token, res.json()["id"])).status_code == 200
        after = await get_lead(client, manager_token, setup["lead"].id)
        assert after["email"] == "new@example.com"
        assert after["source_id"] == setup["src"]["Website"]
