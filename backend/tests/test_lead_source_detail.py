"""
test_lead_source_detail.py — lead sources "Referral" and "Other" need a detail (e.g. who referred the lead).

Covers create and update, case-insensitive source names, sources that do not need a detail, and that a
sales rep cannot change the source detail directly (it needs manager approval like the source itself).
"""

import pytest

from app.models.lead import LeadSource, Lead
from app.models.enums import LeadStatus
from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio


@pytest.fixture
async def sources(db_session):
    rows = {n: LeadSource(name=n, priority="medium") for n in ("Referral", "other", "Walk-in")}
    db_session.add_all(rows.values())
    await db_session.commit()
    return {n.lower(): s.id for n, s in rows.items()}


def new_lead(source_id, detail=None, n=1):
    body = {"name": f"Fresh Lead {n}", "profession": "Engineer", "email": f"fresh{n}@example.com",
            "phone_number": f"98765000{n:02d}", "source_id": source_id}
    if detail is not None:
        body["source_detail"] = detail
    return body


class TestSourceDetail:
    async def test_referral_without_detail_is_refused(self, client, admin_token, sources):
        res = await client.post("/api/v1/leads/", headers=auth_headers(admin_token), json=new_lead(sources["referral"]))
        assert res.status_code == 422
        assert "who referred them" in res.json()["detail"]

    async def test_blank_detail_counts_as_missing(self, client, admin_token, sources):
        res = await client.post("/api/v1/leads/", headers=auth_headers(admin_token), json=new_lead(sources["other"], "   "))
        assert res.status_code == 422

    async def test_referral_with_detail_is_saved(self, client, admin_token, sources):
        res = await client.post("/api/v1/leads/", headers=auth_headers(admin_token),
                                json=new_lead(sources["referral"], "  Referred by an existing client  "))
        assert res.status_code == 201, res.text
        assert res.json()["source_detail"] == "Referred by an existing client"
        assert res.json()["source_name"] == "Referral"

    async def test_other_source_is_case_insensitive(self, client, admin_token, sources):
        res = await client.post("/api/v1/leads/", headers=auth_headers(admin_token), json=new_lead(sources["other"], "Met at a seminar"))
        assert res.status_code == 201, res.text

    async def test_other_sources_do_not_need_detail(self, client, admin_token, sources):
        res = await client.post("/api/v1/leads/", headers=auth_headers(admin_token), json=new_lead(sources["walk-in"]))
        assert res.status_code == 201, res.text
        assert res.json()["source_detail"] is None

    async def test_update_to_referral_needs_detail(self, client, admin_token, sources, sample_lead):
        h = auth_headers(admin_token)
        res = await client.patch(f"/api/v1/leads/{sample_lead.id}", headers=h, json={"source_id": sources["referral"]})
        assert res.status_code == 422
        res = await client.patch(f"/api/v1/leads/{sample_lead.id}", headers=h,
                                 json={"source_id": sources["referral"], "source_detail": "Dr. Sample's colleague"})
        assert res.status_code == 200, res.text
        assert res.json()["source_detail"] == "Dr. Sample's colleague"
        # clearing the detail while the source is still Referral is refused
        res = await client.patch(f"/api/v1/leads/{sample_lead.id}", headers=h, json={"source_detail": ""})
        assert res.status_code == 422

    async def test_sales_rep_cannot_change_source_detail(self, client, sales_rep_token, db_session, lead_source, sales_rep_user):
        lead = Lead(name="Rep Owned", profession="Chef", email="chef@example.com", phone_number="9876500099",
                    status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=sales_rep_user.id)
        db_session.add(lead)
        await db_session.commit()
        res = await client.patch(f"/api/v1/leads/{lead.id}", headers=auth_headers(sales_rep_token), json={"source_detail": "x"})
        assert res.status_code == 403
