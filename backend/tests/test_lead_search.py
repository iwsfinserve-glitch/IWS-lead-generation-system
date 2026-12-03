"""
test_lead_search.py — GET /api/v1/leads/?search= matches every word separately.

Staff reported that searching a name with a space failed: the whole phrase was matched as one string, so a
middle name, an extra space or a different word order found nothing.
"""

import pytest

from app.models.lead import Lead
from app.models.enums import LeadStatus
from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio


@pytest.fixture
async def named_leads(db_session, lead_source, admin_user):
    for name, phone in [("Anna Maria Vanita", "9876500011"), ("Annabel Ray", "9876500012"), ("Ravi Vanita", "9876500013")]:
        db_session.add(Lead(name=name, profession="Teacher", email=f"{name.split()[0].lower()}@example.com",
                            phone_number=phone, status=LeadStatus.in_progress, source_id=lead_source.id,
                            assigned_rep_id=admin_user.id))
    await db_session.commit()


async def names(client, token, search, **params):
    res = await client.get("/api/v1/leads/", headers=auth_headers(token), params={"search": search, **params})
    assert res.status_code == 200, res.text
    return sorted(l["name"] for l in res.json())


class TestLeadSearch:
    async def test_first_and_last_name_with_middle_name(self, client, admin_token, named_leads):
        assert await names(client, admin_token, "Anna Vanita") == ["Anna Maria Vanita"]

    async def test_any_word_order(self, client, admin_token, named_leads):
        assert await names(client, admin_token, "Vanita Anna") == ["Anna Maria Vanita"]

    async def test_extra_spaces_are_ignored(self, client, admin_token, named_leads):
        assert await names(client, admin_token, "  Anna   Vanita ") == ["Anna Maria Vanita"]

    async def test_single_word_still_matches_parts_of_names(self, client, admin_token, named_leads):
        assert await names(client, admin_token, "Vanita") == ["Anna Maria Vanita", "Ravi Vanita"]
        assert await names(client, admin_token, "anna") == ["Anna Maria Vanita", "Annabel Ray"]

    async def test_words_can_mix_fields(self, client, admin_token, named_leads):
        # name word + phone digits
        assert await names(client, admin_token, "Ravi 500013") == ["Ravi Vanita"]

    async def test_limit_for_type_ahead(self, client, admin_token, named_leads):
        res = await client.get("/api/v1/leads/", headers=auth_headers(admin_token), params={"search": "a", "limit": 2})
        assert res.status_code == 200
        assert len(res.json()) == 2
