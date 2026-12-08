"""
test_client_profile_lists.py — a client's tasks and appointments, for the client's page (IWS item 1),
and the order of appointments (IWS item 7).

- On a client's page a manager sees every task and appointment on that client (whoever created or
  booked it); an executive sees their own tasks and every appointment with their client.
- Asking for a client someone may not see is refused (403), for tasks and appointments.
- Appointments come upcoming first (soonest first), then past ones (most recent first).
"""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.security import hash_password
from app.models.enums import LeadStatus, UserRole
from app.models.interaction import Appointment, Task
from app.models.lead import Lead
from app.models.user import User
from tests.conftest import auth_headers


pytestmark = pytest.mark.asyncio


@pytest.fixture
async def client_world(db_session, manager_user, sales_rep_user, lead_source):
    sales_rep_user.manager_id = manager_user.id
    outsider = User(name="Outside Rep", username="out2@example.com", email="out2@example.com", phone_number="9999900051",
                    hashed_password=hash_password("x1234567"), role=UserRole.sales_rep)
    db_session.add(outsider)
    await db_session.commit()
    mine = Lead(name="Rep Client", profession="Teacher", email="rc@example.com", phone_number="9876505501",
                status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=sales_rep_user.id)
    other = Lead(name="Other Client", profession="Teacher", email="oc@example.com", phone_number="9876505502",
                 status=LeadStatus.in_progress, source_id=lead_source.id, assigned_rep_id=outsider.id)
    db_session.add_all([mine, other])
    await db_session.commit()

    now = datetime.now(timezone.utc)
    db_session.add_all([
        Task(user_id=sales_rep_user.id, assigned_by=sales_rep_user.id, lead_id=mine.id, title="Rep's own task"),
        Task(user_id=sales_rep_user.id, assigned_by=manager_user.id, lead_id=mine.id, title="From the manager"),
        Task(user_id=manager_user.id, assigned_by=manager_user.id, lead_id=mine.id, title="Manager's own note"),
    ])

    def appt(title, user_id, days):
        start = now + timedelta(days=days)
        return Appointment(lead_id=mine.id, user_id=user_id, title=title, start_time=start, end_time=start + timedelta(hours=1))
    db_session.add_all([
        appt("Last week", sales_rep_user.id, -7),
        appt("Next week", sales_rep_user.id, 7),
        appt("Tomorrow (booked by manager)", manager_user.id, 1),
        appt("Yesterday", sales_rep_user.id, -1),
    ])
    await db_session.commit()
    return {"mine": mine.id, "other": other.id}


async def titles(client, token, url):
    res = await client.get(url, headers=auth_headers(token))
    assert res.status_code == 200, res.text
    return [x["title"] for x in res.json()]


class TestClientTasks:
    async def test_manager_sees_every_task_on_team_client(self, client, manager_token, client_world):
        got = await titles(client, manager_token, f"/api/v1/tasks/?lead_id={client_world['mine']}")
        assert set(got) == {"Rep's own task", "From the manager", "Manager's own note"}

    async def test_rep_sees_own_tasks_on_their_client(self, client, sales_rep_token, client_world):
        got = await titles(client, sales_rep_token, f"/api/v1/tasks/?lead_id={client_world['mine']}")
        assert set(got) == {"Rep's own task", "From the manager"}

    async def test_hidden_client_is_refused(self, client, manager_token, sales_rep_token, client_world):
        for token in (manager_token, sales_rep_token):
            res = await client.get(f"/api/v1/tasks/?lead_id={client_world['other']}", headers=auth_headers(token))
            assert res.status_code == 403


class TestClientAppointments:
    async def test_order_upcoming_soonest_then_past_latest(self, client, manager_token, client_world):
        got = await titles(client, manager_token, f"/api/v1/appointments/?lead_id={client_world['mine']}")
        assert got == ["Tomorrow (booked by manager)", "Next week", "Yesterday", "Last week"]

    async def test_rep_sees_appointment_the_manager_booked(self, client, sales_rep_token, client_world):
        got = await titles(client, sales_rep_token, f"/api/v1/appointments/?lead_id={client_world['mine']}")
        assert "Tomorrow (booked by manager)" in got and len(got) == 4

    async def test_hidden_client_is_refused(self, client, manager_token, client_world):
        res = await client.get(f"/api/v1/appointments/?lead_id={client_world['other']}", headers=auth_headers(manager_token))
        assert res.status_code == 403

    async def test_own_list_is_ordered_the_same_way(self, client, sales_rep_token, client_world):
        got = await titles(client, sales_rep_token, "/api/v1/appointments/")
        assert got == ["Next week", "Yesterday", "Last week"]
