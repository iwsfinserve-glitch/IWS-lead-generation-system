"""
test_leave_cover.py — handing an away RM's clients to a colleague (IWS call, 10 December 2026).

- An RM hands their own clients to a colleague in the same team; the colleague then sees each client,
  including the WhatsApp history from the away RM's phone. Unassigned leads are not touched.
- Refused: a colleague outside the team, someone else's clients (for an RM), a return date today, a second
  cover for the same person.
- Ending early, or automatically on the return date, gives the clients back; a client moved to a third
  person meanwhile stays where it is.
- The manager's team dashboard shows who is away and who is covering.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.security import hash_password
from app.models.cover import RepCover
from app.models.enums import LeadStatus, UserRole
from app.models.interaction import LeadTimeline
from app.models.lead import Lead
from app.models.user import User
from app.models.whatsapp_message import MessageDirection, WhatsAppMessage
from app.services.cover import end_due_covers, today_ist
from tests.conftest import auth_headers

pytestmark = pytest.mark.asyncio
URL = "/api/v1/covers"


@pytest.fixture
async def office(db_session, manager_user, sales_rep_user, lead_source):
    sales_rep_user.manager_id = manager_user.id
    colleague = User(name="Colleague Rep", username="colleague@example.com", email="colleague@example.com",
                     phone_number="9999900071", hashed_password=hash_password("colleague123"),
                     role=UserRole.sales_rep, manager_id=manager_user.id)
    outsider = User(name="Outsider Rep", username="outsider@example.com", email="outsider@example.com",
                    phone_number="9999900072", hashed_password=hash_password("outsider123"), role=UserRole.sales_rep)
    db_session.add_all([colleague, outsider])
    await db_session.commit()

    def lead(name, owner, status=LeadStatus.in_progress):
        return Lead(name=name, profession="Teacher", email=f"{name.split()[0].lower()}@example.com",
                    phone_number=f"98700{abs(hash(name)) % 100000:05d}", status=status, source_id=lead_source.id,
                    assigned_rep_id=owner.id if owner else None)
    a, b, free = lead("Alpha Client", sales_rep_user), lead("Beta Client", sales_rep_user), lead("Free Lead", None, LeadStatus.unassigned)
    db_session.add_all([a, b, free])
    await db_session.commit()
    db_session.add(WhatsAppMessage(lead_id=a.id, user_id=sales_rep_user.id, sender_phone="1", receiver_phone="2",
                                   direction=MessageDirection.outbound, content="Sharing the factsheet"))
    await db_session.commit()
    return {"rep": sales_rep_user, "colleague": colleague, "outsider": outsider, "a": a.id, "b": b.id, "free": free.id}


async def login(client, username, password):
    res = await client.post("/api/v1/auth/login", data={"username": username, "password": password})
    return res.json()["access_token"]


def body(office, cover="colleague", days=14, **extra):
    return {"away_user_id": office["rep"].id, "cover_user_id": office[cover].id,
            "return_date": (today_ist() + timedelta(days=days)).isoformat(), **extra}


async def owner_of(db_session, lead_id):
    # selecting one column reads the database directly, not the session's cached Lead object
    return (await db_session.execute(select(Lead.assigned_rep_id).where(Lead.id == lead_id))).scalar_one()


class TestHandOver:
    async def test_rm_hands_clients_to_team_colleague(self, client, sales_rep_token, office, db_session):
        res = await client.post(URL, json=body(office, reason="Maternity leave"), headers=auth_headers(sales_rep_token))
        assert res.status_code == 201, res.text
        assert res.json()["clients"] == 2 and res.json()["cover_name"] == "Colleague Rep"
        assert await owner_of(db_session, office["a"]) == office["colleague"].id
        assert await owner_of(db_session, office["free"]) is None                 # unassigned leads are not touched
        events = (await db_session.execute(select(LeadTimeline).where(
            LeadTimeline.lead_id == office["a"], LeadTimeline.event_type == "lead_transferred"))).scalars().all()
        assert events and events[-1].event_metadata["method"] == "leave_cover"

        # the colleague sees the client and the WhatsApp history from the away RM's phone
        token = await login(client, "colleague@example.com", "colleague123")
        assert (await client.get(f"/api/v1/leads/{office['a']}", headers=auth_headers(token))).status_code == 200
        chats = await client.get(f"/api/v1/whatsapp/chats/{office['a']}", headers=auth_headers(token))
        assert chats.status_code == 200 and [m["content"] for m in chats.json()] == ["Sharing the factsheet"]

    async def test_options_for_an_rm(self, client, sales_rep_token, office):
        opts = (await client.get(f"{URL}/options", headers=auth_headers(sales_rep_token))).json()
        assert [p["name"] for p in opts["away"]] == ["Test Rep"]
        assert [p["name"] for p in opts["cover"]] == ["Colleague Rep"]


class TestRefused:
    async def test_colleague_outside_the_team(self, client, sales_rep_token, office):
        res = await client.post(URL, json=body(office, cover="outsider"), headers=auth_headers(sales_rep_token))
        assert res.status_code == 403

    async def test_rm_cannot_hand_over_someone_elses_clients(self, client, office):
        token = await login(client, "colleague@example.com", "colleague123")
        res = await client.post(URL, json=body(office, cover="colleague"), headers=auth_headers(token))
        assert res.status_code == 403

    async def test_return_date_must_be_after_today(self, client, sales_rep_token, office):
        res = await client.post(URL, json=body(office, days=0), headers=auth_headers(sales_rep_token))
        assert res.status_code == 400

    async def test_only_one_cover_at_a_time(self, client, manager_token, office):
        assert (await client.post(URL, json=body(office), headers=auth_headers(manager_token))).status_code == 201
        res = await client.post(URL, json=body(office), headers=auth_headers(manager_token))
        assert res.status_code == 409


class TestGivingBack:
    async def test_end_early_gives_clients_back_except_ones_moved_meanwhile(self, client, manager_token, office, db_session):
        cover_id = (await client.post(URL, json=body(office), headers=auth_headers(manager_token))).json()["id"]
        # meanwhile the manager moves Beta to the outsider
        lead = await db_session.get(Lead, office["b"])
        lead.assigned_rep_id = office["outsider"].id
        await db_session.commit()

        res = await client.post(f"{URL}/{cover_id}/end", headers=auth_headers(manager_token))
        assert res.status_code == 200, res.text
        assert (res.json()["given_back"], res.json()["left_with_others"]) == (1, 1)
        assert await owner_of(db_session, office["a"]) == office["rep"].id
        assert await owner_of(db_session, office["b"]) == office["outsider"].id
        assert (await client.post(f"{URL}/{cover_id}/end", headers=auth_headers(manager_token))).status_code == 400

    async def test_automatic_return_on_the_return_date(self, client, manager_token, office, db_session):
        cover_id = (await client.post(URL, json=body(office), headers=auth_headers(manager_token))).json()["id"]
        record = await db_session.get(RepCover, cover_id)
        record.return_date = today_ist()                                     # the day has come
        await db_session.commit()

        assert await end_due_covers(db_session) == 1
        assert await owner_of(db_session, office["a"]) == office["rep"].id
        assert (await db_session.execute(select(RepCover.status).where(RepCover.id == cover_id))).scalar_one() == "ended"

    async def test_outsider_cannot_end_it(self, client, manager_token, office):
        cover_id = (await client.post(URL, json=body(office), headers=auth_headers(manager_token))).json()["id"]
        token = await login(client, "outsider@example.com", "outsider123")
        assert (await client.post(f"{URL}/{cover_id}/end", headers=auth_headers(token))).status_code == 404


class TestOnTheDashboard:
    async def test_team_overview_shows_who_is_away(self, client, manager_token, office):
        await client.post(URL, json=body(office), headers=auth_headers(manager_token))
        members = {m["name"]: m for m in (await client.get("/api/v1/team/overview", headers=auth_headers(manager_token))).json()["members"]}
        assert members["Test Rep"]["covered_by"] == "Colleague Rep"
        assert members["Test Rep"]["away_until"] == (today_ist() + timedelta(days=14)).isoformat()
        assert members["Colleague Rep"]["covering_for"][0]["name"] == "Test Rep"
