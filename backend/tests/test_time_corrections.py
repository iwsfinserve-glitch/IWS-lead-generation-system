"""
test_time_corrections.py — correcting when a logged note / task outcome really happened (client profile mock-up).

- The author corrects the time with a reason; the logged time stays; the correction is listed (was, now, reason, by).
- A second correction is appended, and "was" is the previous corrected time.
- A manager can correct their RM's entry; another RM cannot; nobody can correct a status change.
- No future times, nothing more than 30 days before it was logged, and a reason is required.
"""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.security import hash_password
from app.models.enums import LeadStatus, UserRole
from app.models.lead import Lead
from app.models.user import User
from tests.conftest import auth_headers

pytestmark = pytest.mark.asyncio


def iso(**delta) -> str:
    return (datetime.now(timezone.utc) + timedelta(**delta)).isoformat()


@pytest.fixture
async def setup(db_session, manager_user, sales_rep_user, lead_source):
    sales_rep_user.manager_id = manager_user.id
    other = User(name="Other Fix", username="otherfix@example.com", email="otherfix@example.com",
                 phone_number="9999900091", hashed_password=hash_password("other12345"), role=UserRole.sales_rep,
                 manager_id=manager_user.id)
    lead = Lead(name="Fix Client", profession="Teacher", email="fixclient@example.com", phone_number="9876500095",
                status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=sales_rep_user.id)
    db_session.add_all([other, lead])
    await db_session.commit()
    return lead.id


async def note(client, token, lead_id):
    res = await client.post(f"/api/v1/leads/{lead_id}/timeline", headers=auth_headers(token),
                            json={"event_type": "note", "event_metadata": {"note": "Plan discussion at the office"}})
    assert res.status_code == 201, res.text
    return res.json()


def fix_url(lead_id, entry_id):
    return f"/api/v1/leads/{lead_id}/timeline/{entry_id}/time"


async def test_author_corrects_and_history_is_kept(client, sales_rep_token, setup):
    entry = await note(client, sales_rep_token, setup)
    first, second = iso(hours=-17), iso(hours=-16)
    res = await client.post(fix_url(setup, entry["id"]), headers=auth_headers(sales_rep_token),
                            json={"occurred_at": first, "reason": "logged the next morning"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["created_at"] == entry["created_at"]                     # the logged time is untouched
    meta = body["event_metadata"]
    assert meta["note"] == "Plan discussion at the office"
    [c] = meta["time_corrections"]
    assert c["reason"] == "logged the next morning" and c["by"] == "Test Rep"

    res = await client.post(fix_url(setup, entry["id"]), headers=auth_headers(sales_rep_token),
                            json={"occurred_at": second, "reason": "it started an hour later"})
    corrections = res.json()["event_metadata"]["time_corrections"]
    assert len(corrections) == 2 and corrections[1]["was"] == corrections[0]["now"]


async def test_manager_may_other_rm_may_not(client, sales_rep_token, manager_token, setup):
    entry = await note(client, sales_rep_token, setup)
    res = await client.post(fix_url(setup, entry["id"]), headers=auth_headers(manager_token),
                            json={"occurred_at": iso(hours=-3), "reason": "checked with the client"})
    assert res.status_code == 200
    token = (await client.post("/api/v1/auth/login", data={"username": "otherfix@example.com", "password": "other12345"})).json()["access_token"]
    res = await client.post(fix_url(setup, entry["id"]), headers=auth_headers(token),
                            json={"occurred_at": iso(hours=-2), "reason": "not mine to change"})
    assert res.status_code == 403


async def test_status_change_cannot_be_corrected(client, sales_rep_token, setup):
    res = await client.patch(f"/api/v1/leads/{setup}", headers=auth_headers(sales_rep_token), json={"status": "potential"})
    assert res.status_code == 200, res.text
    timeline = (await client.get(f"/api/v1/leads/{setup}/timeline", headers=auth_headers(sales_rep_token))).json()
    status_entry = next(e for e in timeline if e["event_type"] == "status_change")
    res = await client.post(fix_url(setup, status_entry["id"]), headers=auth_headers(sales_rep_token),
                            json={"occurred_at": iso(hours=-1), "reason": "trying anyway"})
    assert res.status_code == 400


@pytest.mark.parametrize("when,reason,code", [
    ({"hours": 2}, "logged early", 400),          # future
    ({"days": -31}, "a month ago", 400),          # too far back
    ({"hours": -1}, "no", 422),                   # reason too short
])
async def test_limits(client, sales_rep_token, setup, when, reason, code):
    entry = await note(client, sales_rep_token, setup)
    res = await client.post(fix_url(setup, entry["id"]), headers=auth_headers(sales_rep_token),
                            json={"occurred_at": iso(**when), "reason": reason})
    assert res.status_code == code, res.text
