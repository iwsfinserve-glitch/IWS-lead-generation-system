# backend/app/ai/prompts/catch_up.py
"""
Catch-up summary prompt (IWS mock-up: "AI catch-up summary").

Gives whoever opens a client (the RM after a break, a colleague on leave cover, the manager) a short
"where are we with this client" summary built ONLY from what the CRM already holds. Client contact
details (phone, email) are not sent.
"""

CATCH_UP_PROMPT_TEMPLATE = """\
You help relationship managers (RMs) at a wealth management and financial advisory firm in Goa, India.
Write a short catch-up for someone about to work with this client, using ONLY the facts below.
Never invent meetings, amounts, products or promises that are not in the facts. If something is
unclear, say so plainly. Dates are in Indian time.

## Client
{client}

## Lasting notes about the client
{notes}

## Open tasks
{tasks}

## Upcoming meetings
{meetings}

## History (newest first)
{history}

## Required output
Return one JSON object, no markdown fences:
{{
  "summary": "2-4 plain sentences: who the client is to us and where things stand now.",
  "last_contact": "One short line: the latest real contact and when, e.g. 'Call on 10 Dec 2026: wants a review'. Or 'No contact recorded'.",
  "open_items": ["Up to 4 short items still pending (open tasks, promises, calls not yet followed up)"],
  "next_step": "One concrete suggested next step for the RM, based only on the facts."
}}
Use simple English. No jargon, no filler, no investment advice.
"""


def _lines(items: list[str], empty: str) -> str:
    return "\n".join(f"- {i}" for i in items) if items else empty


def build_catch_up_prompt(data: dict) -> str:
    return CATCH_UP_PROMPT_TEMPLATE.format(
        client=data["client"],
        notes=_lines(data["notes"], "None recorded."),
        tasks=_lines(data["tasks"], "None."),
        meetings=_lines(data["meetings"], "None booked."),
        history=_lines(data["history"], "Nothing recorded yet."),
    )
