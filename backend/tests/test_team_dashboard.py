"""
test_team_dashboard.py — the manager's team dashboard (IWS meeting, 10 December 2026).

- A manager sees only the people who report to them; Back Office and admin see every executive; an
  executive is refused; a manager is refused another manager's person.
- Overview: per person, appointments and tasks per day for 7 days from `start`, free days, overdue tasks,
  number of clients and how many have not been met in 6 months.
- Member week: appointments and tasks placed on the right day; overdue tasks listed.
- Member clients: never met first, then longest since last met; last contact uses notes too.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from app.core.security import hash_password
from app.models.enums import LeadStatus, UserRole
from app.models.interaction import Appointment, LeadTimeline, Task
from app.models.lead import Lead
from app.models.user import User
from tests.conftest import auth_headers

pytestmark = pytest.mark.asyncio

START = date.today() + timedelta(days=14)   # a week safely in the future, so nothing in it has "happened" yet
NOON_IST_UTC_HOUR = 6               # 11:30 IST = 06:00 UTC


def at(day: date, hour_utc: int = NOON_IST_UTC_HOUR) -> datetime:
    return datetime(day.year, day.month, day.day, hour_utc, 0, tzinfo=timezone.utc)


@pytest.fixture
async def team(db_session, manager_user, sales_rep_user, lead_source):
    sales_rep_user.manager_id = manager_user.id
    other = User(name="Other Rep", username="other3@example.com", email="other3@example.com", phone_number="9999900061",
                 hashed_password=hash_password("x1234567"), role=UserRole.sales_rep)
    office = User(name="Office", username="office3@example.com", email="office3@example.com", phone_number="9999900062",
                  hashed_password=hash_password("office1234"), role=UserRole.back_office)
    db_session.add_all([other, office])
    await db_session.commit()

    def lead(name, owner):
        return Lead(name=name, profession="Teacher", email=f"{name.split()[0].lower()}@example.com",
                    phone_number=f"98765{abs(hash(name)) % 100000:05d}", status=LeadStatus.in_progress,
                    source_id=lead_source.id, assigned_rep_id=owner.id)
    never = lead("Never Met", sales_rep_user)
    long_ago = lead("Long Ago", sales_rep_user)
    recent = lead("Recent Meeting", sales_rep_user)
    db_session.add_all([never, long_ago, recent, lead("Other Client", other)])
    await db_session.commit()

    now = datetime.now(timezone.utc)
    rep = sales_rep_user.id
    db_session.add_all([
        # met long ago (8 months) and recently (10 days)
        Appointment(lead_id=long_ago.id, user_id=rep, title="Old review", start_time=now - timedelta(days=240),
                    end_time=now - timedelta(days=240) + timedelta(hours=1)),
        Appointment(lead_id=recent.id, user_id=rep, title="Recent review", start_time=now - timedelta(days=10),
                    end_time=now - timedelta(days=10) + timedelta(hours=1)),
        # the week of 10 Dec: two appointments on day 0, one on day 3
        Appointment(lead_id=recent.id, user_id=rep, title="Thu A", start_time=at(START), end_time=at(START, 7)),
        Appointment(lead_id=never.id, user_id=rep, title="Thu B", start_time=at(START, 9), end_time=at(START, 10)),
        Appointment(lead_id=never.id, user_id=rep, title="Sun", start_time=at(START + timedelta(days=3)),
                    end_time=at(START + timedelta(days=3), 7)),
        # tasks: one due day 1, one due day 6, one overdue, one done (ignored)
        Task(user_id=rep, assigned_by=manager_user.id, lead_id=never.id, title="Fri task", priority="high", due=START + timedelta(days=1)),
        Task(user_id=rep, assigned_by=rep, title="Wed task", due=START + timedelta(days=6)),
        Task(user_id=rep, assigned_by=rep, title="Late task", due=date.today() - timedelta(days=3)),
        Task(user_id=rep, assigned_by=rep, title="Done task", due=START + timedelta(days=2), status="completed"),
        # a note on "Never Met" counts as contact, not as a meeting
        LeadTimeline(lead_id=never.id, user_id=rep, event_type="note", event_metadata={"note": "Called, will visit"}),
    ])
    await db_session.commit()
    return {"rep": sales_rep_user, "other": other, "never": never.id, "long_ago": long_ago.id, "recent": recent.id}


@pytest.fixture
async def office_token(client, team):
    res = await client.post("/api/v1/auth/login", data={"username": "office3@example.com", "password": "office1234"})
    return res.json()["access_token"]


async def get(client, token, url, status=200):
    res = await client.get(url, headers=auth_headers(token))
    assert res.status_code == status, res.text
    return res.json()


class TestWhoSeesWhom:
    async def test_manager_sees_own_team_only(self, client, manager_token, team):
        body = await get(client, manager_token, "/api/v1/team/overview")
        assert [m["name"] for m in body["members"]] == ["Test Rep"]

    async def test_back_office_sees_every_executive(self, client, office_token, team):
        body = await get(client, office_token, "/api/v1/team/overview")
        assert {m["name"] for m in body["members"]} == {"Test Rep", "Other Rep"}

    async def test_executive_is_refused(self, client, sales_rep_token, team):
        await get(client, sales_rep_token, "/api/v1/team/overview", 403)

    async def test_manager_refused_other_teams_person(self, client, manager_token, team):
        await get(client, manager_token, f"/api/v1/team/members/{team['other'].id}/week", 403)
        await get(client, manager_token, f"/api/v1/team/members/{team['other'].id}/clients", 403)


class TestOverview:
    async def test_week_counts(self, client, manager_token, team):
        body = await get(client, manager_token, f"/api/v1/team/overview?start={START}")
        assert body["days"][0] == START.isoformat() and body["days"][-1] == (START + timedelta(days=6)).isoformat()
        m = body["members"][0]
        assert m["appointments"] == [2, 0, 0, 1, 0, 0, 0]
        assert m["tasks"] == [0, 1, 0, 0, 0, 0, 1]
        assert m["week_appointments"] == 3 and m["week_tasks"] == 2
        assert m["free_days"] == 3
        assert m["overdue_tasks"] == 1
        assert m["clients"] == 3
        assert m["not_met_6_months"] == 2          # never met + met 8 months ago


class TestMemberWeek:
    async def test_items_on_the_right_day(self, client, manager_token, team):
        body = await get(client, manager_token, f"/api/v1/team/members/{team['rep'].id}/week?start={START}")
        days = {d["date"]: d for d in body["days"]}
        assert [a["title"] for a in days[START.isoformat()]["appointments"]] == ["Thu A", "Thu B"]
        assert days[START.isoformat()]["appointments"][0]["lead_name"] == "Recent Meeting"
        assert [t["title"] for t in days[(START + timedelta(days=1)).isoformat()]["tasks"]] == ["Fri task"]
        assert days[(START + timedelta(days=1)).isoformat()]["tasks"][0]["assigned_by_me"] is True
        assert [t["title"] for t in body["overdue_tasks"]] == ["Late task"]


class TestMemberClients:
    async def test_longest_not_met_first(self, client, manager_token, team):
        body = await get(client, manager_token, f"/api/v1/team/members/{team['rep'].id}/clients")
        assert [c["name"] for c in body["items"]] == ["Never Met", "Long Ago", "Recent Meeting"]
        never = body["items"][0]
        assert never["last_met"] is None and never["not_met_6_months"] is True
        assert never["last_contact"] is not None            # the note counts as contact
        assert body["items"][2]["not_met_6_months"] is False
        assert body["not_met_6_months"] == 2 and body["total"] == 3

    async def test_filter_not_met_only(self, client, manager_token, team):
        body = await get(client, manager_token, f"/api/v1/team/members/{team['rep'].id}/clients?not_met_only=true")
        assert [c["name"] for c in body["items"]] == ["Never Met", "Long Ago"]


class TestActivity:
    """IWS call, 10 Dec 2026: is each RM actually emailing, messaging and meeting clients?"""

    async def test_counts_only_the_rms_own_work(self, client, manager_token, team, db_session):
        from app.models.whatsapp_message import MessageDirection, WhatsAppMessage
        rep = team["rep"].id
        past = date.today() - timedelta(days=30)                  # a finished week
        inside, outside = at(past + timedelta(days=2)), at(past - timedelta(days=3))
        db_session.add_all([
            LeadTimeline(lead_id=team["never"], user_id=rep, event_type="email_sent", created_at=inside,
                         event_metadata={"subject": "Your portfolio"}),
            LeadTimeline(lead_id=team["never"], user_id=rep, event_type="email_sent", created_at=inside,      # automatic
                         event_metadata={"appointment_id": 1, "subject": "Appointment confirmed"}),
            LeadTimeline(lead_id=team["never"], user_id=rep, event_type="email_sent", created_at=outside,     # other week
                         event_metadata={"subject": "Earlier"}),
            LeadTimeline(lead_id=team["never"], user_id=rep, event_type="note", created_at=inside,
                         event_metadata={"note": "Visited"}),
            WhatsAppMessage(lead_id=team["never"], user_id=rep, sender_phone="1", receiver_phone="2",
                            direction=MessageDirection.outbound, content="Hello", timestamp=inside),
            WhatsAppMessage(lead_id=team["never"], user_id=rep, sender_phone="2", receiver_phone="1",          # client's reply
                            direction=MessageDirection.inbound, content="Hi", timestamp=inside),
            Appointment(lead_id=team["never"], user_id=rep, title="Held", start_time=inside, end_time=inside + timedelta(hours=1)),
        ])
        await db_session.commit()

        body = await get(client, manager_token, f"/api/v1/team/overview?start={past}")
        assert body["activity_from"] == past.isoformat()
        act = body["members"][0]["activity"]
        assert (act["emails"], act["whatsapp_sent"], act["notes"], act["meetings_held"]) == (1, 1, 1, 1)
        assert act["last_active"] is not None

        week = await get(client, manager_token, f"/api/v1/team/members/{rep}/week?start={past}")
        assert week["activity"]["emails"] == 1

    async def test_future_week_shows_the_last_7_days(self, client, manager_token, team):
        body = await get(client, manager_token, f"/api/v1/team/overview?start={date.today() + timedelta(days=14)}")
        # "today" is India's date on the server; allow for the test machine being on the other side of midnight
        assert body["activity_to"] in {(date.today() + timedelta(days=d)).isoformat() for d in (-1, 0, 1)}
        assert body["members"][0]["activity"]["notes"] == 1           # the fixture's note, written just now
