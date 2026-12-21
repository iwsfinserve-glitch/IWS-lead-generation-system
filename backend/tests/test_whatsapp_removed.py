"""WhatsApp was removed on 14 Dec 2026 (the RMs said they don't use it).

Old WhatsApp history stays in the database and in the client's history; the WhatsApp screens,
sending, linking a phone and the incoming-message webhook are gone.
"""
from tests.conftest import auth_headers
from app.main import app


def test_no_whatsapp_routes_left():
    paths = [getattr(r, "path", "") for r in app.routes]
    assert not [p for p in paths if "whatsapp" in p]


async def test_whatsapp_endpoints_are_gone(client, sales_rep_token):
    res = await client.get("/api/v1/whatsapp/chats", headers=auth_headers(sales_rep_token))
    assert res.status_code == 404


async def test_whatsapp_no_longer_a_task_outcome(client, sales_rep_token):
    res = await client.post("/api/v1/tasks/self", headers=auth_headers(sales_rep_token), json={"title": "Follow up"})
    task = res.json()["id"]
    res = await client.patch(f"/api/v1/tasks/{task}", headers=auth_headers(sales_rep_token),
                             json={"status": "completed", "outcome": "Messaged", "outcome_type": "whatsapp"})
    assert res.status_code == 422
