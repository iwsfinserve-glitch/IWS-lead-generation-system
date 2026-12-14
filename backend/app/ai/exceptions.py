# backend/app/ai/exceptions.py
"""
AI-specific exception hierarchy.

AIServiceError          — base; wraps any Gemini SDK failure
AIRateLimitError        — 429 / quota exhausted from Gemini
AIResponseParsingError  — response did not match the expected JSON schema after retry
AIInsufficientDataError — sparse-data guard fired; caller should not call Gemini
"""


class AIServiceError(Exception):
    """Base exception for all AI service failures."""
    pass


class AIRateLimitError(AIServiceError):
    """Raised when Gemini returns a rate-limit / quota-exhausted error (HTTP 429)."""
    pass


class AIResponseParsingError(AIServiceError):
    """Raised when the Gemini response cannot be parsed into the expected Pydantic schema
    even after the one-shot schema-correction retry."""
    pass


class AIInsufficientDataError(AIServiceError):
    """Raised when a feature's pre-condition check determines there is not enough data
    to produce a meaningful AI result (e.g. fewer interactions than threshold)."""
    pass


def friendly_ai_error(exc: BaseException) -> str:
    """Plain message for staff when an AI call fails.

    The technical error (which can be long and mention API details) is logged
    on the server; staff only see what to do next.
    """
    chain, seen = [], exc
    while seen is not None and len(chain) < 10:
        chain.append(seen)
        seen = seen.__cause__ or seen.__context__
    if any(isinstance(e, AIRateLimitError) for e in chain):
        return ("AI is unavailable for a few minutes: the usage limit has been reached. "
                "Please try again shortly.")
    text = " ".join(str(e) for e in chain).lower()
    if "not_found" in text or "no longer available" in text or "api key not valid" in text \
            or "permission_denied" in text:
        return ("AI is unavailable because of a server setting (model name or key). "
                "Please tell the admin.")
    return ("AI is unavailable right now. Please try again in a few minutes; "
            "if it keeps failing, tell the admin.")
