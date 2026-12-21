"""
test_client_calls.py — "client called, not met" (IWS meeting, 10 December 2026).

- Logging a call; it waits for 2 days, then is overdue.
- A meeting held after the call clears it; a meeting only booked for later does not (but is shown).
- Overdue calls appear on the manager's team dashboard and are notified once to the RM and the manager.
- Closing without a meeting needs a reason, which is kept.
- Only people who can see the client can log or read its calls.
"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.security import hash_password
from app.models.enums import LeadStatus, UserRole
from app.models.interaction import Appointment, LeadTimeline, Notification
from app.models.lead import Lead
from app.models.user import User
from app.services.client_calls import alert_overdue_calls
from tests.conftest import auth_headers

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def setup(db_session, manager_user, sales_rep_user, lead_source):
    sales_rep_user.manager_id = manager_user.id
    other = User(name="Other Rep", username="other9@example.com", email="other9@example.com", phone_number="9999900091",
                 hashed_password=hash_password("other12345"), role=UserRole.sales_rep)
    lead = Lead(name="Calling Client", profession="Doctor", email="calling@example.com", phone_number="9876500091",
                status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=sales_rep_user.id)
    db_session.add_all([other, lead])
    await db_session.commit()
    return {"lead": lead.id, "rep": sales_rep_user.id, "manager": manager_user.id}


def ago(**kw):
    return (datetime.now(timezone.utc) - timedelta(**kw)).isoformat()


async def log(client, token, lead_id, **body):
    res = await client.post(f"/api/v1/leads/{lead_id}/calls", json=body, headers=auth_headers(token))
    assert res.status_code == 201, res.text
    return res.json()


async def overview_flag(client, manager_token):
    res = await client.get("/api/v1/team/overview", headers=auth_headers(manager_token))
    return res.json()["members"][0]["called_not_met"]


async def notes_count(db_session, user_id):
    return (await db_session.execute(select(func.count(Notification.id)).where(
        Notification.user_id == user_id, Notification.notification_type == "client_call_overdue"))).scalar_one()


class TestStates:
    async def test_new_call_is_waiting_and_logged_on_the_timeline(self, client, sales_rep_token, setup, db_session):
        call = await log(client, sales_rep_token, setup["lead"], note="Wants to review his SIP")
        assert call["state"] == "waiting" and call["note"] == "Wants to review his SIP"
        events = (await db_session.execute(select(LeadTimeline.event_type).where(LeadTimeline.lead_id == setup["lead"]))).scalars().all()
        assert "client_called" in events

    async def test_not_met_after_two_days_is_overdue_and_flagged(self, client, sales_rep_token, manager_token, setup, db_session):
        call = await log(client, sales_rep_token, setup["lead"], called_at=ago(days=3))
        assert call["state"] == "overdue" and call["days_waiting"] == 3
        assert await overview_flag(client, manager_token) == 1
        week = (await client.get(f"/api/v1/team/members/{setup['rep']}/week", headers=auth_headers(manager_token))).json()
        assert [c["lead_name"] for c in week["calls_waiting"]] == ["Calling Client"]

        assert await alert_overdue_calls(db_session) == 1
        assert await notes_count(db_session, setup["rep"]) == 1
        assert await notes_count(db_session, setup["manager"]) == 1
        assert await alert_overdue_calls(db_session) == 0                 # told once only

    async def test_meeting_held_after_the_call_clears_it(self, client, sales_rep_token, manager_token, setup, db_session):
        await log(client, sales_rep_token, setup["lead"], called_at=ago(days=3))
        start = datetime.now(timezone.utc) - timedelta(days=1)
        db_session.add(Appointment(lead_id=setup["lead"], user_id=setup["rep"], title="Visit", start_time=start,
                                   end_time=start + timedelta(hours=1)))
        await db_session.commit()
        calls = (await client.get(f"/api/v1/leads/{setup['lead']}/calls", headers=auth_headers(sales_rep_token))).json()
        assert calls[0]["state"] == "met" and calls[0]["met_at"]
        assert await overview_flag(client, manager_token) == 0
        assert await alert_overdue_calls(db_session) == 0

    async def test_meeting_only_booked_for_later_still_overdue_but_shown(self, client, sales_rep_token, setup, db_session):
        await log(client, sales_rep_token, setup["lead"], called_at=ago(days=3))
        start = datetime.now(timezone.utc) + timedelta(days=4)
        db_session.add(Appointment(lead_id=setup["lead"], user_id=setup["rep"], title="Visit", start_time=start,
                                   end_time=start + timedelta(hours=1)))
        await db_session.commit()
        call = (await client.get(f"/api/v1/leads/{setup['lead']}/calls", headers=auth_headers(sales_rep_token))).json()[0]
        assert call["state"] == "overdue" and call["next_booked"]


class TestClosing:
    async def test_close_needs_a_reason_and_keeps_it(self, client, sales_rep_token, manager_token, setup):
        call = await log(client, sales_rep_token, setup["lead"], called_at=ago(days=3))
        url = f"/api/v1/client-calls/{call['id']}/close"
        assert (await client.post(url, json={"reason": "no"}, headers=auth_headers(sales_rep_token))).status_code == 422
        res = await client.post(url, json={"reason": "Client said he will call back in January"}, headers=auth_headers(sales_rep_token))
        assert res.status_code == 200 and res.json()["state"] == "closed"
        assert res.json()["closed_reason"] == "Client said he will call back in January"
        assert await overview_flag(client, manager_token) == 0
        assert (await client.post(url, json={"reason": "Again, closing"}, headers=auth_headers(sales_rep_token))).status_code == 400


class TestAccess:
    async def test_outsider_cannot_log_or_read(self, client, setup):
        res = await client.post("/api/v1/auth/login", data={"username": "other9@example.com", "password": "other12345"})
        token = res.json()["access_token"]
        assert (await client.get(f"/api/v1/leads/{setup['lead']}/calls", headers=auth_headers(token))).status_code == 403
        assert (await client.post(f"/api/v1/leads/{setup['lead']}/calls", json={}, headers=auth_headers(token))).status_code == 403

    async def test_call_time_must_be_recent(self, client, sales_rep_token, setup):
        for when in (ago(days=-1), ago(days=40)):
            res = await client.post(f"/api/v1/leads/{setup['lead']}/calls", json={"called_at": when}, headers=auth_headers(sales_rep_token))
            assert res.status_code == 400
