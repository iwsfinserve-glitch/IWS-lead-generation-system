"""Leave cover moves tasks too, and the meetings the RM chooses (IWS answer, 14 December 2026).

- All the away RM's open tasks go to the colleague; finished or cancelled ones stay.
- Upcoming meetings before the return date are offered in a preview; only the ticked ones move. A meeting
  after the return date, or someone else's meeting, is never moved even if its id is sent.
- Ending the cover gives back tasks still open and meetings not yet happened, if still with the colleague.
"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models.interaction import Appointment, Task
from app.services.cover import today_ist
from tests.conftest import auth_headers
from tests.test_leave_cover import URL, body, office  # noqa: F401  (fixture)

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def work(db_session, office):  # noqa: F811
    rep, colleague = office["rep"].id, office["colleague"].id
    soon = datetime.now(timezone.utc) + timedelta(days=2)
    rows = {
        "open": Task(user_id=rep, assigned_by=rep, lead_id=office["a"], title="Send factsheet"),
        "done": Task(user_id=rep, assigned_by=rep, title="Old task", status="completed"),
        "theirs": Task(user_id=colleague, assigned_by=colleague, title="Colleague's own"),
        "m1": Appointment(lead_id=office["a"], user_id=rep, title="Review with Alpha", start_time=soon,
                          end_time=soon + timedelta(hours=1)),
        "m2": Appointment(lead_id=office["b"], user_id=rep, title="Review with Beta", start_time=soon + timedelta(days=1),
                          end_time=soon + timedelta(days=1, hours=1)),
        "later": Appointment(lead_id=office["a"], user_id=rep, title="After the leave", start_time=soon + timedelta(days=30),
                             end_time=soon + timedelta(days=30, hours=1)),
    }
    db_session.add_all(rows.values())
    await db_session.commit()
    return {k: v.id for k, v in rows.items()}


async def owner(db_session, model, item_id):
    return (await db_session.execute(select(model.user_id).where(model.id == item_id))).scalar_one()


async def test_preview_lists_tasks_and_meetings_before_return(client, sales_rep_token, office, work):  # noqa: F811
    res = await client.get(f"{URL}/preview", headers=auth_headers(sales_rep_token), params={
        "away_user_id": office["rep"].id, "return_date": (today_ist() + timedelta(days=14)).isoformat()})
    assert res.status_code == 200, res.text
    assert res.json()["open_tasks"] == 1
    assert [m["title"] for m in res.json()["appointments"]] == ["Review with Alpha", "Review with Beta"]
    assert res.json()["appointments"][0]["client"] == "Alpha Client"


async def test_preview_refused_for_someone_else(client, sales_rep_token, office, work):  # noqa: F811
    res = await client.get(f"{URL}/preview", headers=auth_headers(sales_rep_token), params={
        "away_user_id": office["colleague"].id, "return_date": (today_ist() + timedelta(days=14)).isoformat()})
    assert res.status_code == 403


async def test_tasks_move_and_only_ticked_meetings(client, sales_rep_token, office, work, db_session):  # noqa: F811
    res = await client.post(URL, headers=auth_headers(sales_rep_token),
                            json=body(office, appointment_ids=[work["m1"], work["later"]]))
    assert res.status_code == 201, res.text
    assert (res.json()["tasks"], res.json()["appointments"]) == (1, 1)
    colleague, rep = office["colleague"].id, office["rep"].id
    assert await owner(db_session, Task, work["open"]) == colleague
    assert await owner(db_session, Task, work["done"]) == rep                  # finished work stays
    assert await owner(db_session, Appointment, work["m1"]) == colleague       # ticked
    assert await owner(db_session, Appointment, work["m2"]) == rep             # not ticked: the RM keeps it
    assert await owner(db_session, Appointment, work["later"]) == rep          # after the return date: never moved


async def test_end_gives_back_open_tasks_and_future_meetings(client, sales_rep_token, manager_token, office, work, db_session):  # noqa: F811
    res = await client.post(URL, headers=auth_headers(sales_rep_token), json=body(office, appointment_ids=[work["m1"]]))
    cover_id = res.json()["id"]
    # meanwhile the colleague finishes nothing; end early
    res = await client.post(f"{URL}/{cover_id}/end", headers=auth_headers(manager_token))
    assert res.status_code == 200, res.text
    assert (res.json()["tasks_given_back"], res.json()["meetings_given_back"]) == (1, 1)
    rep = office["rep"].id
    assert await owner(db_session, Task, work["open"]) == rep
    assert await owner(db_session, Appointment, work["m1"]) == rep
    assert await owner(db_session, Task, work["theirs"]) == office["colleague"].id   # the colleague's own work untouched


async def test_finished_task_stays_with_the_colleague(client, sales_rep_token, manager_token, office, work, db_session):  # noqa: F811
    cover_id = (await client.post(URL, headers=auth_headers(sales_rep_token), json=body(office))).json()["id"]
    task = await db_session.get(Task, work["open"])
    task.status = "completed"
    await db_session.commit()
    await client.post(f"{URL}/{cover_id}/end", headers=auth_headers(manager_token))
    assert await owner(db_session, Task, work["open"]) == office["colleague"].id    # who did it keeps it
