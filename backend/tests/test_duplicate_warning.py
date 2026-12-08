"""
test_duplicate_warning.py — adding a lead that already exists says who has it (IWS decision B4).

The message names the owner ("assigned to Outside Rep"), or says it is one of your own, or that it is
unassigned and can be claimed. It never repeats the existing lead's phone or email, because the person
adding it may not be allowed to see that lead. The public website form keeps its general message.
"""

import pytest

from app.core.security import hash_password
from app.models.enums import LeadStatus, UserRole
from app.models.lead import Lead
from app.models.user import User
from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio

EXISTING = {"name": "Kavya Shet", "email": "kavya@example.com", "phone_number": "9876502201"}


async def add_existing(db_session, lead_source, owner_id):
    db_session.add(Lead(**EXISTING, profession="Doctor", source_id=lead_source.id, assigned_rep_id=owner_id,
                        status=LeadStatus.in_progress if owner_id else LeadStatus.unassigned))
    await db_session.commit()


async def try_add(client, token, lead_source):
    return await client.post("/api/v1/leads/", headers=auth_headers(token),
                             json={**EXISTING, "profession": "Doctor", "source_id": lead_source.id})


class TestDuplicateWarning:
    async def test_names_the_other_owner_without_details(self, client, db_session, sales_rep_token, lead_source):
        outsider = User(name="Outside Rep", username="o@example.com", email="o@example.com", phone_number="9999900019",
                        hashed_password=hash_password("x123456"), role=UserRole.sales_rep)
        db_session.add(outsider)
        await db_session.commit()
        await add_existing(db_session, lead_source, outsider.id)

        res = await try_add(client, sales_rep_token, lead_source)
        assert res.status_code == 400
        detail = res.json()["detail"]
        assert detail == "This person is already a lead, assigned to Outside Rep."
        assert EXISTING["phone_number"] not in detail and EXISTING["email"] not in detail

    async def test_own_lead(self, client, db_session, sales_rep_user, sales_rep_token, lead_source):
        await add_existing(db_session, lead_source, sales_rep_user.id)
        res = await try_add(client, sales_rep_token, lead_source)
        assert res.json()["detail"] == "This person is already one of your leads."

    async def test_unassigned_lead_points_to_claiming(self, client, db_session, sales_rep_token, lead_source):
        await add_existing(db_session, lead_source, None)
        res = await try_add(client, sales_rep_token, lead_source)
        assert "unassigned" in res.json()["detail"] and "claim" in res.json()["detail"]
