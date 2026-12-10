"""
test_client_notes.py — lasting client notes (IWS meeting, 10 December 2026).

- The client's RM writes them; the timeline records which fields changed; "last updated by" is kept.
- The manager reads them but cannot edit (unless the client is the manager's own); Back Office can edit.
- Someone who cannot see the client cannot read them.
- PAN, Aadhaar and bank-account-like numbers are refused; an ordinary phone number is not.
"""

import pytest
from sqlalchemy import select

from app.core.security import hash_password
from app.models.enums import LeadStatus, UserRole
from app.models.interaction import LeadTimeline
from app.models.lead import Lead
from app.models.user import User
from tests.conftest import auth_headers

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def setup(db_session, manager_user, sales_rep_user, lead_source):
    sales_rep_user.manager_id = manager_user.id
    office = User(name="Office Notes", username="officenotes@example.com", email="officenotes@example.com",
                  phone_number="9999900081", hashed_password=hash_password("office12345"), role=UserRole.back_office)
    other = User(name="Other Notes", username="othernotes@example.com", email="othernotes@example.com",
                 phone_number="9999900082", hashed_password=hash_password("other12345"), role=UserRole.sales_rep)
    lead = Lead(name="Notes Client", profession="Teacher", email="notesclient@example.com", phone_number="9876500081",
                status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=sales_rep_user.id)
    mine = Lead(name="Manager Client", profession="Doctor", email="mgrclient@example.com", phone_number="9876500082",
                status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=manager_user.id)
    db_session.add_all([office, other, lead, mine])
    await db_session.commit()
    return {"lead": lead.id, "mine": mine.id}


async def login(client, username, password):
    return (await client.post("/api/v1/auth/login", data={"username": username, "password": password})).json()["access_token"]


def url(lead_id):
    return f"/api/v1/leads/{lead_id}/client-notes"


def values(body):
    return {f["key"]: f["value"] for f in body["fields"]}


class TestEditing:
    async def test_rm_writes_and_timeline_records_what_changed(self, client, sales_rep_token, setup, db_session):
        empty = (await client.get(url(setup["lead"]), headers=auth_headers(sales_rep_token))).json()
        assert empty["can_edit"] is True and empty["updated_at"] is None and all(v is None for v in values(empty).values())

        res = await client.put(url(setup["lead"]), json={"meeting_preference": "Thursdays after 5 pm, at home",
                                                        "review_frequency": "Every 3 months"},
                               headers=auth_headers(sales_rep_token))
        assert res.status_code == 200, res.text
        body = res.json()
        assert values(body)["meeting_preference"] == "Thursdays after 5 pm, at home"
        assert body["updated_by_name"] == "Test Rep" and body["updated_at"]

        events = (await db_session.execute(select(LeadTimeline).where(
            LeadTimeline.lead_id == setup["lead"], LeadTimeline.event_type == "client_notes_updated"))).scalars().all()
        assert len(events) == 1 and events[0].event_metadata["changed"] == ["Meeting preference", "Review frequency"]

        # saving the same again logs nothing new
        await client.put(url(setup["lead"]), json={"meeting_preference": "Thursdays after 5 pm, at home",
                                                  "review_frequency": "Every 3 months"}, headers=auth_headers(sales_rep_token))
        events = (await db_session.execute(select(LeadTimeline.id).where(
            LeadTimeline.lead_id == setup["lead"], LeadTimeline.event_type == "client_notes_updated"))).scalars().all()
        assert len(events) == 1

    async def test_saving_nothing_on_an_empty_client_creates_nothing(self, client, sales_rep_token, setup):
        body = (await client.put(url(setup["lead"]), json={}, headers=auth_headers(sales_rep_token))).json()
        assert body["updated_at"] is None


class TestWhoMay:
    async def test_manager_reads_but_cannot_edit_teams_client(self, client, sales_rep_token, manager_token, setup):
        await client.put(url(setup["lead"]), json={"avoid": "Morning calls"}, headers=auth_headers(sales_rep_token))
        body = (await client.get(url(setup["lead"]), headers=auth_headers(manager_token))).json()
        assert body["can_edit"] is False and values(body)["avoid"] == "Morning calls"
        res = await client.put(url(setup["lead"]), json={"avoid": "Changed"}, headers=auth_headers(manager_token))
        assert res.status_code == 403

    async def test_manager_edits_own_client(self, client, manager_token, setup):
        res = await client.put(url(setup["mine"]), json={"family": "Son's education goal, 2031"}, headers=auth_headers(manager_token))
        assert res.status_code == 200

    async def test_back_office_edits(self, client, setup):
        token = await login(client, "officenotes@example.com", "office12345")
        res = await client.put(url(setup["lead"]), json={"contact_preference": "WhatsApp, not calls"}, headers=auth_headers(token))
        assert res.status_code == 200

    async def test_outsider_cannot_read(self, client, setup):
        token = await login(client, "othernotes@example.com", "other12345")
        assert (await client.get(url(setup["lead"]), headers=auth_headers(token))).status_code == 403


class TestSensitive:
    @pytest.mark.parametrize("text", ["PAN ABCDE1234F", "Aadhaar 1234 5678 9012", "Account 123456789012345"])
    async def test_identity_and_bank_numbers_refused(self, client, sales_rep_token, setup, text):
        res = await client.put(url(setup["lead"]), json={"other": text}, headers=auth_headers(sales_rep_token))
        assert res.status_code == 400 and "compliance" in res.json()["detail"]

    async def test_phone_number_is_fine(self, client, sales_rep_token, setup):
        res = await client.put(url(setup["lead"]), json={"contact_preference": "Call her husband on 9876543210"},
                               headers=auth_headers(sales_rep_token))
        assert res.status_code == 200
